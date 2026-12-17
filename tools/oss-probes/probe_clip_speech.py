"""Read-only local comparison of source and clip speech detection. No caption or prompt input."""

from __future__ import annotations

import argparse
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from factory.backend.asr import transcript
from factory.backend.asr.audio import read_asr_audio, sample_after, sample_at, time_of_sample
from factory.backend.asr.config import asr_config
from factory.backend.asr.faster_whisper_backend import EngineSpec, open_backend
from factory.backend.asr.models import validate_model_directory
from factory.backend.asr.types import Interval

SECOND = 1_000_000
MAX_READS = 12


def gaps(clip, occupied):
    """Complement of word and speech intervals. A segment may bridge an entire gap."""
    cursor = clip.start_us
    for start, end in occupied:
        if start >= clip.end_us:
            break
        if end <= cursor or start >= end:
            continue
        if start - cursor >= 3 * SECOND:
            yield Interval(cursor, start)
        cursor = max(cursor, end)
    if clip.end_us - cursor >= 3 * SECOND:
        yield Interval(cursor, clip.end_us)


def windows(gap, events):
    """Keep distinct 6/8/10 s contexts inside the gap containing a complete local trigger."""
    spans = set()
    for seconds in (6, 8, 10):
        size = min(seconds * SECOND, gap.length_us)
        last = gap.end_us - size
        starts = {gap.start_us, last}
        if seconds == 8:
            starts.update(range(gap.start_us, last, 4 * SECOND))
        for start in starts:
            if any(start <= event.start_us and event.end_us <= start + size for event in events):
                spans.add((start, start + size))
    return sorted(spans)


def inspect(engine, samples, doc, options, clips):
    if not 1 <= len(clips) <= 5 or any(
        c.end_us > doc["duration_us"] or not 0 < c.length_us <= 60 * SECOND for c in clips
    ):
        raise ValueError("Expected 1-5 source cuts of at most 60 seconds inside the transcript")
    original = engine.detect_speech(samples, options)
    if [[v.start_us, v.end_us] for v in original] != doc["speech_intervals_us"]:
        raise ValueError("Cannot reproduce source VAD intervals with this audio and configuration")

    occupied = sorted([tuple(v) for v in doc["speech_intervals_us"]] + [
        (w["start_us"], w["end_us"]) for seg in doc["segments"] for w in seg["words"]
    ])
    report = []
    reads = {}
    for clip in clips:
        first = sample_at(clip.start_us)
        cut = samples[first:sample_after(clip.end_us)]
        # Exclude padding from the evidence. A nearby retained word can otherwise spill into a gap.
        local = engine.detect_speech(cut, replace(options, vad_speech_pad_ms=0))
        events = [Interval(time_of_sample(first + sample_after(s.start_us)),
                           time_of_sample(first + sample_after(s.end_us))) for s in local if s.length_us]
        checks = []
        for gap in gaps(clip, occupied):
            inside = [v for v in events if gap.start_us <= v.start_us and v.end_us <= gap.end_us]
            spans = windows(gap, inside)
            for span in spans:
                if span not in reads and len(reads) < MAX_READS:
                    reads[span] = len(reads)
            checks.append(dict(gap=asdict(gap), local_unpadded=[asdict(v) for v in inside],
                               reads=[reads[s] for s in spans if s in reads],
                               skipped_budget=[s for s in spans if s not in reads]))
        report.append(dict(clip=asdict(clip), checks=checks))
    raw = []
    if reads:
        engine.load()
        for start, end in reads:
            span = Interval(start, end)
            result = engine.transcribe_span(samples, span, options, language=doc["language"])
            raw.append(dict(span=asdict(span), result=asdict(result)))
    return dict(time_domain="SOURCE", unit="us", clips=report, unverified_reads=raw)


def check_digest(path, expected):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"Digest mismatch for {path.name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wav", type=Path)
    parser.add_argument("transcript", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("--wav-sha256", required=True)
    parser.add_argument("--transcript-sha256", required=True)
    parser.add_argument("--clip", type=int, nargs=2, metavar=("START_US", "END_US"), action="append", required=True)
    args = parser.parse_args()
    clips = [Interval(a, b) for a, b in args.clip]
    check_digest(args.transcript, args.transcript_sha256)
    check_digest(args.wav, args.wav_sha256)
    pcm = read_asr_audio(args.wav, expected_frames=None)
    doc = json.loads(args.transcript.read_bytes())
    transcript.validate_document(doc, duration_us=pcm.duration_us)
    config = asr_config(ROOT / "configs")
    pin = config.models["small"]
    model = validate_model_directory("small", pin, args.model, verify_hashes=True)
    engine = open_backend(EngineSpec(model, "CPU", "int8", 4, config.decode.seed))
    try:
        options = config.decode_options()
        result = inspect(engine, engine.samples(pcm), doc, options, clips)
        result.update(model=pin.revision, versions=engine.versions, language=doc["language"],
                      source_options=asdict(options), wav_sha256=args.wav_sha256,
                      transcript_sha256=args.transcript_sha256)
        print(json.dumps(result, indent=2, allow_nan=False))
    finally:
        engine.close()


if __name__ == "__main__":
    main()
