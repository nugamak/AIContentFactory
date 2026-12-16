"""Compare two local ASR clocks on the same cut. Emit listening cues only, before AR-1."""

from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from factory.backend.asr.audio import read_asr_audio, sample_after, sample_at, time_of_sample
from factory.backend.asr.config import asr_config
from factory.backend.asr.faster_whisper_backend import EngineSpec, open_backend
from factory.backend.asr.models import validate_model_directory
from factory.backend.asr.types import Interval, Word
from compare_asr_word_clock import lexical

MAX_DRIFT_US = 600_000
SECOND_ONSET_LEAD_US = 1_000_000


def pairs(words):
    """Preserve repetitions. No matching through a missing word or a changed second token."""
    items = [(lexical(w.text), w) for w in words]
    found = defaultdict(list)
    for (x, a), (y, b) in zip(items, items[1:]):
        if x and y and x != y:
            found[x, y].append((a, b))
    return found


def block(word: Word, speech: list[Interval]):
    # faster-whisper restores both edges using the word midpoint, including zero-length words.
    mid = (word.start_us + word.end_us) // 2
    return next((i for i, t in enumerate(speech) if t.start_us <= mid < t.end_us), None)


def alerts(normal, contiguous, speech, duration_us):
    """Two competing readings of one sample range. Neither clock is an edit instruction."""
    other = pairs(contiguous)
    for key, occurrences in pairs(normal).items():
        if len(occurrences) != 1 or len(other.get(key, ())) != 1:
            continue
        a, b = occurrences[0]
        if not 0 <= a.start_us <= a.end_us < b.start_us < b.end_us <= duration_us:
            continue
        i, j = block(a, speech), block(b, speech)
        if i is None or j is None or i >= j:
            continue
        left, right = speech[i].end_us, speech[j].start_us
        collapsed = a.start_us == a.end_us
        if left >= right or (not collapsed and a.end_us <= left and b.start_us >= right):
            continue

        c, d = other[key][0]
        if not left <= c.start_us < c.end_us <= d.start_us < d.end_us <= duration_us:
            continue
        if abs(a.start_us - c.start_us) <= MAX_DRIFT_US or c.start_us > speech[j].end_us:
            continue
        # The second word is the anchor. Its time must overlap and its end must agree.
        if max(b.start_us, d.start_us) >= min(b.end_us, d.end_us) or abs(b.end_us - d.end_us) > MAX_DRIFT_US:
            continue
        if j > i + 1 and not any(t.overlaps(Interval(c.start_us, c.end_us)) for t in speech[i + 1:j]):
            continue
        cue = {
            "action": "LISTEN_ONLY",
            "reason": "ZERO_DURATION" if collapsed else "WORD_CROSSES_VAD_BREAK",
            "words": [a.text, b.text],
            "vad_us": [[a.start_us, a.end_us], [b.start_us, b.end_us]],
            "contiguous_us": [[c.start_us, c.end_us], [d.start_us, d.end_us]],
            "retained_blocks": [i, j],
        }
        # A stable anchor end can hide an early start. The word can span another
        # break, so the continuous onset may fall in a later retained block.
        lead = right - b.start_us
        if lead > SECOND_ONSET_LEAD_US:
            for k in range(j, len(speech)):
                if speech[k].start_us <= d.start_us < speech[k].end_us:
                    # The overlap check above puts this onset inside b as well.
                    cue["second_word_check"] = {
                        "reason": "ONSET_BEFORE_RETAINED_BLOCK",
                        "lead_us": lead,
                        "contiguous_onset_block": k,
                    }
                    break
        yield cue


def compare(engine, samples, options, start, end, language):
    if not 0 <= start < end <= time_of_sample(len(samples)) or end - start > 30_000_000:
        raise ValueError("Expected one positive source cut of at most 30 seconds")
    if not options.vad_filter or not options.word_timestamps:
        raise ValueError("The baseline needs VAD and word timestamps")
    first = sample_at(start)
    cut = samples[first:sample_after(end)]
    duration = time_of_sample(len(cut))
    speech = engine.detect_speech(cut, options)
    report = dict(clip_origin_us=time_of_sample(first), duration_us=duration, time_domain="CLIP",
                  speech_us=[[t.start_us, t.end_us] for t in speech], alerts=[])
    if len(speech) < 2:
        return dict(report, status="NO_VAD_BREAK")
    engine.load()
    main = engine.transcribe(cut, options, language=language, on_segment=lambda _: None)
    uninterrupted = engine.transcribe_span(cut, Interval(0, duration), options, language=main.language.code)
    normal = [w for s in main.segments for w in s.words]
    continuous = [w for s in uninterrupted.segments for w in s.words]
    report.update(status="COMPARED", language=main.language.code, counts=[len(normal), len(continuous)],
                  alerts=list(alerts(normal, continuous, speech, duration)))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wav", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--clip", type=int, nargs=2, required=True, metavar=("START_US", "END_US"))
    parser.add_argument("--language", help="Existing language code, otherwise detect on the main pass")
    args = parser.parse_args()
    with args.wav.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != args.sha256:
            raise ValueError("Unexpected prepared WAV digest")
    pcm = read_asr_audio(args.wav, expected_frames=None)
    config = asr_config(ROOT / "configs")
    pin = config.models["small"]
    model = validate_model_directory("small", pin, args.model, verify_hashes=True)
    engine = open_backend(EngineSpec(model, "CPU", "int8", 4, config.decode.seed))
    try:
        result = compare(engine, engine.samples(pcm), config.decode_options(), *args.clip, args.language)
        result.update(audio_sha256=args.sha256, model=pin.revision, versions=engine.versions,
                      requested_language=args.language, requested_source_us=args.clip)
        print(json.dumps(result, indent=2, allow_nan=False))
    finally:
        engine.close()


if __name__ == "__main__":
    main()
