"""Compare Factory pause cuts with AMI's independent, speaker-specific word timing."""

import argparse
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time
import wave
from xml.etree import ElementTree
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from factory.backend.asr import transcript
from factory.backend.asr.audio import read_asr_audio
from factory.backend.asr.config import asr_config
from factory.backend.asr.coverage import CoverageParams, recover_uncovered
from factory.backend.asr.faster_whisper_backend import EngineSpec, open_backend
from factory.backend.asr.models import validate_local_model
from factory.backend.asr.words import flag_hallucinations, sanitize_segments
from factory.backend.review import pause_cuts
from factory.backend.selection.transcript_view import token_of, view_of

US = 1_000_000
RATE = 16_000
WINDOW = 30 * US
MATCH_MARGIN = 500_000
SILENCE_PATTERN = re.compile(r"silence_(start|end): (-?[\d.]+)")
RELEASE = "ami_public_manual_1.6.2.zip"
ANNOTATIONS_SHA256 = "b56e5babb2496b8795deeeda7e71178d7fbc9963f94276cf2a3f4b56ebbc9f9d"
MIRROR = "722d8891643e1e4dc62cfd0d198fa05a1646c3cc"
MEETINGS = {
    "ES2004a": "3e2560b19bee6952c7c7ce041b0f1ea8a7ea9468044c4eea79d2a2c67e24ab0f",
    "IS1009a": "6eb5a0ede0d9e72794f976ce7bea5b78133eae969f99b4c5418b43c2468d25b1",
    "TS3003a": "b6ce59ff735c234afdd94b13744aa26f6785af746170543fd03b33160e920a6d",
}


@dataclass(frozen=True)
class ReferenceWord:
    start: int
    end: int
    channel: str
    token: str


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify(path, expected):
    if digest(path) != expected:
        raise ValueError(f"{path.name} does not match the recorded AMI release")


def references(archive, meeting):
    words = []
    for channel in "ABCD":
        name = f"words/{meeting}.{channel}.words.xml"
        for node in ElementTree.fromstring(archive.read(name)).iter("w"):
            token = token_of(node.text or "")
            if not token or "starttime" not in node.attrib or "endtime" not in node.attrib:
                continue
            start = int(Decimal(node.attrib["starttime"]) * US)
            end = int(Decimal(node.attrib["endtime"]) * US)
            if start < end:
                words.append(ReferenceWord(start, end, channel, token))
    return sorted(words, key=lambda word: (word.start, word.end, word.channel))


def union(spans):
    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = merged[-1][0], max(end, merged[-1][1])
        elif start < end:
            merged.append((start, end))
    return merged


def reference_activity(words):
    by_channel = defaultdict(list)
    for word in words:
        by_channel[word.channel].append((word.start, word.end))
    changes = defaultdict(int)
    for spans in by_channel.values():
        for start, end in union(spans):
            changes[start] += 1
            changes[end] -= 1
    speech, overlap = [], []
    active = previous = 0
    for stamp, change in sorted(changes.items()):
        if active:
            speech.append((previous, stamp))
        if active >= 2:
            overlap.append((previous, stamp))
        active += change
        previous = stamp
    return union(speech), union(overlap)


def intersection(start, end, left, right):
    return max(0, min(end, right) - max(start, left))


def window_reference(words, start, end):
    return [ReferenceWord(max(word.start, start)-start, min(word.end, end)-start, word.channel, word.token)
            for word in words if word.start < end and start < word.end]


def choose_windows(words, duration):
    candidates = []
    for start in range(0, min(duration, 600 * US) - WINDOW + 1, WINDOW):
        sample = window_reference(words, start, start + WINDOW)
        speech, overlap = reference_activity(sample)
        spoken = sum(end - begin for begin, end in speech)
        talking_together = sum(end - begin for begin, end in overlap)
        quiet_gaps = sum(b - a >= 600_000 for (_, a), (b, _) in zip(speech, speech[1:]))
        if spoken >= WINDOW // 3 and quiet_gaps:
            candidates.append((start, talking_together, quiet_gaps))
    high = sorted(candidates, key=lambda w: (-w[1], w[0]))[:2]
    control = min((w for w in candidates if w not in high), key=lambda w: (w[1], -w[2], w[0]))
    return [(start, "overlap") for start, _, _ in high] + [(control[0], "control")]


def read_window(source, output, start):
    with wave.open(str(source), "rb") as wav:
        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (RATE, 1, 2):
            raise ValueError("Expected the pinned mono PCM16 16 kHz headset mix")
        wav.setpos(start * RATE // US)
        frames = WINDOW * RATE // US
        data = wav.readframes(frames)
    if len(data) != frames * 2:
        raise ValueError("Incomplete AMI window")
    write_wav(output, data)
    return data


def write_wav(path, data):
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        wav.writeframes(data)


def asr(engine, config, options, path, *, language="en"):
    pcm = read_asr_audio(path, expected_frames=None)
    samples = engine.samples(pcm)
    speech = engine.detect_speech(samples, options)
    result = engine.transcribe(samples, options, language=language, on_segment=lambda _: None)
    segments, sanitisation = sanitize_segments(result.segments, duration_us=pcm.duration_us,
                                               min_word_us=config.ar1.min_word_ms * 1000)
    segments = flag_hallucinations(segments, config.hallucination, audio_end_us=pcm.duration_us)
    recovery = recover_uncovered(engine, samples, segments, speech=speech, params=CoverageParams.from_config(config.g12),
                                 options=options, language=result.language.code, duration_us=pcm.duration_us,
                                 min_word_us=config.ar1.min_word_ms * 1000, guard=config.hallucination,
                                 clock=time.perf_counter, check_cancelled=lambda: None)
    return transcript.build_document(language=result.language, duration_us=pcm.duration_us, segments=recovery.segments,
                                     speech=speech, ratio_before=recovery.ratio_before, ratio_after=recovery.ratio_after,
                                     speech_us=recovery.speech_us, budget_exhausted=recovery.budget_exhausted,
                                     attempts=recovery.attempts, warnings=recovery.warnings, sanitisation=sanitisation)


def outside_silence(ffmpeg, path):
    """Protect sound outside the existing FFmpeg silencedetect filter's quiet intervals."""
    run = subprocess.run([ffmpeg, "-hide_banner", "-nostdin", "-i", path,
                          "-af", "silencedetect=noise=-42dB:d=0.3", "-f", "null", "-"],
                         capture_output=True, text=True, timeout=30, check=True)
    silence = []
    start = None
    for event, time_s in SILENCE_PATTERN.findall(run.stderr):
        stamp = min(WINDOW, max(0, int(Decimal(time_s) * US)))
        if event == "start":
            start = stamp
        elif start is not None:
            silence.append((start, stamp))
            start = None
    if start is not None:
        silence.append((start, WINDOW))
    protected = []
    last = 0
    for begin, end in union(silence):
        if last < begin:
            protected.append((last, begin))
        last = end
    if last < WINDOW:
        protected.append((last, WINDOW))
    return tuple(protected)


def veto_frames(timeline, intervals):
    """Keep the original cut proposal as an upper bound on removed footage."""
    fps = pause_cuts.FPS
    pad = pause_cuts.PAD_US
    protected = union(((begin-pad)*fps//US, ((end+pad)*fps+US-1)//US) for begin, end in intervals)
    remaining = []
    minimum = (pause_cuts.LONG_PAUSE_US - 2*pad) * fps // US
    for start, end in timeline.cuts:
        cursor = start
        for left, right in protected:
            if right <= cursor:
                continue
            if left >= end:
                break
            if left - cursor >= minimum:
                remaining.append((cursor, left))
            cursor = max(cursor, right)
            if cursor >= end:
                break
        if end - cursor >= minimum:
            remaining.append((cursor, end))
    strongest = sorted(remaining, key=lambda span: span[0] - span[1])[:pause_cuts.MAX_CUTS]
    return pause_cuts.Timeline(tuple(sorted(strongest)))


def score_edges(view, reference):
    possible = defaultdict(list)
    for i, word in enumerate(reference):
        possible[word.token].append((i, word))
    pairs = []
    for word in view.words:
        nearby = [(i, match) for i, match in possible[word.token]
                  if abs(word.start_us - match.start) <= MATCH_MARGIN]
        if len(nearby) == 1:
            index, match = nearby[0]
            pairs.append((index, max(abs(word.start_us - match.start), abs(word.end_us - match.end))))
    errors = defaultdict(list)
    for index, error in pairs:
        errors[index].append(error)
    agreed = sorted(group[0] for group in errors.values() if len(group) == 1)
    return {"unique_word_matches": len(agreed), "edge_error_ge_100ms": sum(e >= 100_000 for e in agreed),
            "p90_edge_error_us": agreed[(9 * len(agreed) - 1) // 10] if agreed else None}


def score_cuts(timeline, words, speech, overlap):
    cuts = [(a * US // pause_cuts.FPS, b * US // pause_cuts.FPS) for a, b in timeline.cuts]
    speech_removed = sum(intersection(a, b, left, right) for a, b in cuts for left, right in speech)
    overlap_removed = sum(intersection(a, b, left, right) for a, b in cuts for left, right in overlap)
    affected = []
    for word in words:
        removed = sum(intersection(a, b, word.start, word.end) for a, b in cuts)
        if removed:
            affected.append({"channel": word.channel, "start_us": word.start, "end_us": word.end, "removed_us": removed})
    return {"cuts_us": cuts, "count": len(cuts), "removed_us": WINDOW - timeline.relative_us(WINDOW),
            "annotated_speech_removed_us": speech_removed, "annotated_overlap_removed_us": overlap_removed,
            "annotated_words_touched": len(affected),
            "annotated_words_losing_ge_100ms": sum(w["removed_us"] >= 100_000 for w in affected),
            "most_affected_words": sorted(affected, key=lambda w: -w["removed_us"])[:4]}


def audition(directory, pcm, timeline):
    parts = []
    offset = 0
    for start, end in timeline.cuts:
        parts.append(pcm[offset:2 * (start * RATE // pause_cuts.FPS)])
        offset = 2 * (end * RATE // pause_cuts.FPS)
    parts.append(pcm[offset:])
    write_wav(directory, b"".join(parts))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("assets", "models", "ffmpeg", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    verify(args.assets / RELEASE, ANNOTATIONS_SHA256)
    for meeting, sha in MEETINGS.items():
        verify(args.assets / f"{meeting}.Mix-Headset.wav", sha)
    args.output.mkdir()
    config = asr_config(ROOT / "configs")
    model = validate_local_model("small", config.models["small"], args.models)
    options = config.decode_options()
    engine = open_backend(EngineSpec(model=model, device="CPU", compute_type="int8", cpu_threads=4, seed=0))
    engine.load()
    receipt = {"annotation_sha256": ANNOTATIONS_SHA256, "audio_mirror_sha": MIRROR, "audio_sha256": MEETINGS,
               "asr_model": model.repo, "asr_revision": model.revision, "asr_versions": engine.versions,
               "ffmpeg_sha256": digest(args.ffmpeg), "silence_gate": "-42 dB, at least 0.3 s",
               "window_us": WINDOW, "windows": []}
    try:
        with ZipFile(args.assets / RELEASE) as archive:
            for meeting in MEETINGS:
                words = references(archive, meeting)
                recording = args.assets / f"{meeting}.Mix-Headset.wav"
                with wave.open(str(recording), "rb") as wav:
                    duration = wav.getnframes() * US // wav.getframerate()
                for start, role in choose_windows(words, duration):
                    tag = f"{meeting}-{start // US}"
                    sample = window_reference(words, start, start + WINDOW)
                    speech, overlap = reference_activity(sample)
                    original = args.output / f"{tag}-original.wav"
                    pcm = read_window(recording, original, start)
                    now = time.perf_counter()
                    doc = asr(engine, config, options, original)
                    raw = transcript.dumps(doc)
                    view = view_of(doc, transcript_sha256=hashlib.sha256(raw).hexdigest())
                    factory = pause_cuts.plan(view, 0, WINDOW)
                    guarded = veto_frames(factory, view.speech_us)
                    signal_protection = view.speech_us + outside_silence(args.ffmpeg, original)
                    combined = veto_frames(factory, signal_protection)
                    for label, timeline in (("factory", factory), ("vad-guard", guarded), ("combined", combined)):
                        audition(args.output / f"{tag}-{label}.wav", pcm, timeline)
                    row = {"meeting": meeting, "start_us": start, "role": role, "annotated_words": len(sample),
                           "annotated_overlap_us": sum(b-a for a,b in overlap), "asr_words": len(view.words),
                           "asr_elapsed_s": round(time.perf_counter()-now, 3), "edges": score_edges(view, sample),
                           "input_pcm_sha256": hashlib.sha256(pcm).hexdigest(),
                           "transcript_sha256": view.transcript_sha256,
                           "factory": score_cuts(factory, sample, speech, overlap),
                           "vad_guard": score_cuts(guarded, sample, speech, overlap),
                           "combined": score_cuts(combined, sample, speech, overlap)}
                    receipt["windows"].append(row)
                    (args.output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
                    print(tag, role, row["factory"]["annotated_words_losing_ge_100ms"],
                          row["vad_guard"]["annotated_words_losing_ge_100ms"],
                          row["combined"]["annotated_words_losing_ge_100ms"], flush=True)
    finally:
        engine.close()


if __name__ == "__main__":
    main()
