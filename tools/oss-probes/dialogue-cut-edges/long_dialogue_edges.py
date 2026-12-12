"""Replay the Factory shortlist on three longer mixed-headset conversations."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
import wave

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools/oss-probes"))
from prepare_frozen_word_alignment import ami_tracks
from factory.backend.asr.config import asr_config
from factory.backend.asr.coverage import CoverageParams, recover_uncovered
from factory.backend.asr.faster_whisper_backend import EngineSpec, open_backend
from factory.backend.asr.models import validate_local_model
from factory.backend.asr.transcript import build_document, dumps
from factory.backend.asr.words import flag_hallucinations, sanitize_segments
from factory.backend.selection.config import selection_config
from factory.backend.selection.pool import build_pool
from factory.backend.selection.transcript_view import view_of


WINDOWS = (("ES2004a", 360), ("IS1009a", 420), ("TS3003a", 20))
HELD_OUT = (("ES2004a", 480), ("IS1009a", 290), ("TS3003a", 180))
RATE = 16000
DURATION_S = 120


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def file_sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def audio_slice(ffmpeg, media, start):
    return subprocess.check_output([
        ffmpeg, "-nostdin", "-v", "error", "-ss", str(start), "-i", str(media), "-t", str(DURATION_S),
        "-map", "0:a:0", "-vn", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "pipe:1",
    ], timeout=30)


def reference_tracks(ami, meeting, origin):
    result = []
    for channel, rows in ami_tracks(ami / "ami_public_manual_1.6.2.zip", meeting):
        bounds = [(round((left - origin) * 1_000_000), round((right - origin) * 1_000_000))
                  for left, right, _ in rows if left < origin + DURATION_S and right > origin]
        result.append((channel, bounds))
    return result


def reference_overlap_us(tracks):
    events = []
    for channel, bounds in tracks:
        events.extend((max(0, left), channel, 1) for left, _ in bounds)
        events.extend((min(DURATION_S * 1_000_000, right), channel, -1) for _, right in bounds)
    active = {channel: 0 for channel, _ in tracks}
    previous = total = 0
    for when, channel, step in sorted(events):
        if sum(count > 0 for count in active.values()) >= 2:
            total += when - previous
        active[channel] += step
        previous = when
    return total


def containing(tracks, cut_us, margin_us):
    return sorted({channel for channel, bounds in tracks
                   if any(left + margin_us < cut_us < right - margin_us for left, right in bounds)})


def window_wav(raw, location, offsets, path):
    def frame(relative_us):
        return max(0, min(len(raw), 2 * round((location + relative_us) * RATE / 1_000_000)))

    with wave.open(str(path), "wb") as target:
        target.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        target.writeframes(raw[frame(offsets[0]):frame(offsets[1])])


def analyse(engine, config, meeting, origin, output, ami, ffmpeg):
    audio = ami / f"{meeting}.Mix-Headset.wav"
    raw = audio_slice(ffmpeg, audio, origin)
    samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
    duration_us = len(samples) * 1_000_000 // RATE
    if duration_us != DURATION_S * 1_000_000:
        raise ValueError(f"{meeting}: unexpected duration")
    minimum = config.ar1.min_word_ms * 1000
    options = config.decode_options()
    speech = engine.detect_speech(samples, options)
    decoded = engine.transcribe(samples, options, language="en", on_segment=lambda _: None)
    fixed, sanitisation = sanitize_segments(decoded.segments, duration_us=duration_us, min_word_us=minimum)
    safe = flag_hallucinations(fixed, config.hallucination, audio_end_us=duration_us)
    recovery = recover_uncovered(
        engine, samples, safe, speech=speech, params=CoverageParams.from_config(config.g12), options=options,
        language="en", duration_us=duration_us, min_word_us=minimum, guard=config.hallucination, clock=time.monotonic,
    )
    doc = build_document(
        language=decoded.language, duration_us=duration_us, segments=recovery.segments, speech=speech,
        ratio_before=recovery.ratio_before, ratio_after=recovery.ratio_after, speech_us=recovery.speech_us,
        budget_exhausted=recovery.budget_exhausted, attempts=recovery.attempts, warnings=recovery.warnings,
        sanitisation=sanitisation,
    )
    payload = dumps(doc)
    view = view_of(doc, transcript_sha256=sha256(payload))
    pool = build_pool(view, selection_config(ROOT / "configs"))
    tracks = reference_tracks(ami, meeting, origin)
    short = {i for i, word in enumerate(w for segment in doc["segments"] for w in segment["words"])
             if "SHORT_WORD" in word["flags"]}
    (output / f"{meeting}.transcript.local.json").write_bytes(payload)
    edges = []
    for candidate_index, candidate in enumerate(pool["candidates"], start=1):
        for side, field, word_key in (("start", "start_us", "first_word"), ("end", "end_us", "last_word")):
            cut = candidate[field]
            i = candidate[word_key]
            guarded = containing(tracks, cut, 60_000)
            channels = containing(tracks, cut, 0)
            tag = f"{meeting}-{candidate_index:02d}-{side}"
            if guarded:
                context = (-1_000_000, 1_000_000)
                kept = (0, 1_000_000) if side == "start" else (-1_000_000, 0)
                window_wav(raw, cut, context, output / f"{tag}-reference.wav")
                window_wav(raw, cut, kept, output / f"{tag}-retained.wav")
            edges.append({
                "audition_key": tag, "source_us": origin * 1_000_000 + cut,
                "word_zero_duration": view.words[i].start_us == view.words[i].end_us,
                "word_flagged_short": i in short, "reference_speakers_inside_word": channels,
                "reference_speakers_inside_word_by_60_ms": guarded,
                "factory_vad_at_cut": any(interval.start_us < cut < interval.end_us for interval in speech),
            })
    return {
        "meeting": meeting, "source_in_s": origin, "source_out_s": origin + DURATION_S, "source_sha256": file_sha256(audio),
        "pcm_sha256": sha256(raw), "transcript_sha256": view.transcript_sha256, "words": len(view.words),
        "short_words": len(short), "zero_words": sum(word.start_us == word.end_us for word in view.words),
        "reference_overlap_us": reference_overlap_us(tracks), "recovery_attempts": len(recovery.attempts),
        "selection_config_sha256": pool["config_sha256"], "qualified_windows": pool["stats"]["windows"],
        "candidate_count": len(pool["candidates"]), "edges": edges,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("ami", "ffmpeg", "model-store", "output-dir"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--holdout", action="store_true")
    args = parser.parse_args()
    cohort, output = (HELD_OUT, args.output_dir / "holdout") if args.holdout else (WINDOWS, args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    config = asr_config(ROOT / "configs")
    profile = config.profiles[config.defaults.cpu]
    model = validate_local_model(profile.model, config.models[profile.model], args.model_store)
    engine = open_backend(EngineSpec(model, "CPU", profile.compute_type, 4, config.decode.seed))
    try:
        engine.load()
        for meeting, origin in cohort:
            result = analyse(engine, config, meeting, origin, output, args.ami, args.ffmpeg)
            (output / f"{meeting}.numeric.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            print(meeting, "words", result["words"], "candidates", result["candidate_count"],
                  "overlap seconds", result["reference_overlap_us"] / 1_000_000, flush=True)
        print("model", model.identity(), "annotations", file_sha256(args.ami / "ami_public_manual_1.6.2.zip"), flush=True)
    finally:
        engine.close()


if __name__ == "__main__":
    main()
