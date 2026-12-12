"""Compare existing Factory word timing and two same-model frozen-text alignment paths."""

import argparse
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time

from compare_asr_word_clock import align as match_words, error_summary, lexical


ROOT = Path(__file__).resolve().parents[2]
RATE = 16_000


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def metrics(reference, observed):
    counts = Counter()
    starts, ends, matches = [], [], []
    for op, i, j in match_words(reference, observed):
        counts[op] += 1
        if op == "equal":
            left = round(observed[j][1] - reference[i][1], 2)
            right = round(observed[j][2] - reference[i][2], 2)
            starts.append(left)
            ends.append(right)
            matches.append([i, j, left, right])
    return {
        "reference_words": len(reference),
        "matched": len(matches),
        "edits": sum(counts[op] for op in ("insertion", "deletion", "substitution")),
        "both_within_one_frame_24fps": sum(max(abs(a), abs(b)) * 24 <= 1000 for a, b in zip(starts, ends, strict=True)),
        "both_within_100_ms": sum(max(abs(a), abs(b)) <= 100 for a, b in zip(starts, ends, strict=True)),
        "onset": error_summary(starts),
        "offset": error_summary(ends),
        "matched_errors_ms": matches,
    }


def direct_alignment(model, tokenizer_type, pcm, text, language):
    tokenizer = tokenizer_type(model.hf_tokenizer, model.model.is_multilingual, task="transcribe", language=language)
    segment = {"seek": 0, "start": 0.0, "end": len(pcm) / RATE, "tokens": tokenizer.encode(" " + text.strip())}
    features = model.feature_extractor(pcm)
    encoder = model.encode(features[:, :model.feature_extractor.nb_max_frames])
    model.add_word_timestamps(
        segments=[[segment]], tokenizer=tokenizer, encoder_output=encoder,
        num_frames=round(len(pcm) / model.feature_extractor.hop_length),
        prepend_punctuations="\"'“¿([{-", append_punctuations="\"'.。,，!！?？:：”)]}、",
        last_speech_timestamp=0.0,
    )
    return [[word["word"], word["start"] * 1000, word["end"] * 1000] for word in segment["words"]]


def stable_alignment(aligner, model, pcm, text, language):
    result = aligner(model, pcm, text, language=language, verbose=None)
    if result is None:
        return []
    return [[word.word, word.start * 1000, word.end * 1000]
            for segment in result.segments for word in (segment.words or ())]


def inspect_rows(rows, duration_ms):
    measurements = []
    previous_end = 0.0
    counts = Counter()
    for token, first, last in rows:
        if not lexical(token):
            continue
        first, last = float(first), float(last)
        if not math.isfinite(first) or not math.isfinite(last):
            raise ValueError("Non-finite word timestamp")
        counts["zero_or_negative"] += first >= last
        counts["overlapping"] += first + .01 < previous_end
        counts["out_of_bounds"] += min(first, last) < 0 or max(first, last) > duration_ms + .01
        previous_end = last
        measurements.append([token.strip(), round(first, 2), round(last, 2)])
    return measurements, dict(counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("fixtures", "model-store", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
    sys.path.insert(0, str(ROOT))
    import numpy as np
    import torch
    from importlib.metadata import version
    from faster_whisper.tokenizer import Tokenizer
    from stable_whisper.alignment import align as stable_align
    from factory.backend.asr.config import asr_config
    from factory.backend.asr.faster_whisper_backend import EngineSpec, open_backend
    from factory.backend.asr.models import validate_local_model
    from factory.backend.asr.words import sanitize_segments

    fixture = json.loads(args.fixtures.read_bytes())
    config = asr_config(ROOT / "configs")
    profile = config.profiles[config.defaults.cpu]
    model = validate_local_model(profile.model, config.models[profile.model], args.model_store)
    if model.identity() != fixture["model"]:
        raise ValueError("Use the earlier verified Factory ASR model")
    engine = open_backend(EngineSpec(model, "CPU", profile.compute_type, 4, config.decode.seed))
    engine.load()
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    decode = config.decode_options()

    def factory_decode(samples, _, language):
        result = engine.transcribe(samples, decode, language=language, on_segment=lambda _: None)
        segments, _ = sanitize_segments(result.segments, duration_us=round(len(samples) * 1_000_000 / RATE),
                                        min_word_us=config.ar1.min_word_ms * 1000)
        return [[w.text, w.start_us / 1000, w.end_us / 1000] for s in segments for w in s.words]

    methods = {
        "factory": factory_decode,
        "direct": lambda pcm, text, language: direct_alignment(engine._model, Tokenizer, pcm, text, language),
        "stable": lambda pcm, text, language: stable_alignment(stable_align, engine._model, pcm, text, language),
    }
    results = {}
    try:
        for case in fixture["cases"]:
            key = case["key"]
            path = args.fixtures.parent / case["pcm_file"]
            if digest(path) != case["pcm_sha256"]:
                raise ValueError(f"{key} waveform differs from the fixture")
            samples = np.frombuffer(path.read_bytes(), dtype="<i2").astype(np.float32) / 32768
            if len(samples) != case["samples"]:
                raise ValueError(f"{key} sample count differs from the fixture")
            duration = len(samples) * 1000 / RATE
            reference = case["reference"] or [[word, 0, 0] for word in case["transcript"].split() if lexical(word)]
            current = {}
            for name, run in methods.items():
                start = time.perf_counter()
                words, errors = inspect_rows(run(samples, case["transcript"], case["language"]), duration)
                relative = metrics(reference, words)
                if case["reference"] is None:
                    relative = {key: relative[key] for key in ("reference_words", "matched", "edits")}
                current[name] = {"metrics": relative, "timing_violations": errors,
                                 "elapsed_s": round(time.perf_counter() - start, 3), "words": words}
            print(key, {name: (x["metrics"]["edits"], x["metrics"].get("both_within_one_frame_24fps"))
                        for name, x in current.items()}, flush=True)
            results[key] = current
        control = fixture["cases"][0]
        sample_path = args.fixtures.parent / control["pcm_file"]
        samples = np.frombuffer(sample_path.read_bytes(), dtype="<i2").astype(np.float32) / 32768
        first, rest = control["transcript"].split(" ", 1)
        wrong_text = f"{first} xylophone {rest}"
        absent_word = {}
        for name in ("direct", "stable"):
            rows, _ = inspect_rows(methods[name](samples, wrong_text, "en"), len(samples) * 1000 / RATE)
            absent_word[name] = [[start, end] for word, start, end in rows if lexical(word) == "xylophone"]
        packet = {
            "fixture_sha256": digest(args.fixtures), "model": model.identity(), "versions": engine.versions,
            "stable_ts": version("stable-ts"), "torch": torch.__version__, "absent_word_probe": absent_word,
            "outcomes": results,
        }
        payload = json.dumps(packet, ensure_ascii=False, indent=2)
        with args.output.open("x", encoding="utf-8", newline="\n") as f:
            f.write(payload + "\n")
    finally:
        engine.close()


if __name__ == "__main__":
    main()
