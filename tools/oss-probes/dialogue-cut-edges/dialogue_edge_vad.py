"""Flag measured speech at frozen Factory cut points without moving an edge."""

import argparse
from dataclasses import replace
import json
import math
from pathlib import Path

import numpy as np

from long_dialogue_edges import ROOT, RATE, audio_slice, sha256
from factory.backend.asr.config import asr_config
from factory.backend.asr.faster_whisper_backend import EngineSpec, open_backend
from factory.backend.asr.models import validate_local_model


VARIANTS = ((0.5, 400), (0.35, 400), (0.25, 400), (0.35, 80))


def dbfs(samples):
    if not len(samples):
        return None
    return round(20 * math.log10(max(float(np.sqrt(np.mean(samples ** 2))), 1e-8)), 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("ami", "ffmpeg", "model-store", "output-dir"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--holdout", action="store_true")
    args = parser.parse_args()
    output = args.output_dir / "holdout" if args.holdout else args.output_dir
    config = asr_config(ROOT / "configs")
    profile = config.profiles[config.defaults.cpu]
    model = validate_local_model(profile.model, config.models[profile.model], args.model_store)
    data = [json.loads(path.read_bytes()) for path in sorted(output.glob("*.numeric.json"))]
    if len(data) != 3:
        raise ValueError(f"{output} must contain all three meeting receipts")
    engine = open_backend(EngineSpec(model, "CPU", profile.compute_type, 4, config.decode.seed))
    try:
        for item in data:
            origin = item["source_in_s"]
            duration = (item["source_out_s"] - origin) * 1_000_000
            raw = audio_slice(args.ffmpeg, args.ami / f'{item["meeting"]}.Mix-Headset.wav', origin)
            if sha256(raw) != item["pcm_sha256"]:
                raise ValueError(f'{item["meeting"]}: PCM differs from the selection run')
            samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
            detectors = {}
            for threshold, padding in VARIANTS:
                options = replace(config.decode_options(), vad_threshold=threshold, vad_speech_pad_ms=padding)
                detectors[f"{threshold}/{padding}"] = engine.detect_speech(samples, options)
            for edge in item["edges"]:
                cut = edge["source_us"] - origin * 1_000_000
                edge["interior"] = 500_000 <= cut <= duration - 500_000
                hits = {key: any(x.start_us < cut < x.end_us for x in speech) for key, speech in detectors.items()}
                if hits["0.5/400"] != edge["factory_vad_at_cut"]:
                    raise ValueError("The original VAD configuration did not reproduce")
                edge["vad"] = hits
                position = round(cut * RATE / 1_000_000)
                width = round(.06 * RATE)
                edge["rms_dbfs_60ms"] = [dbfs(samples[max(0, position - width):position]),
                                          dbfs(samples[position:min(len(samples), position + width)])]
    finally:
        engine.close()
    scored = [edge for item in data for edge in item["edges"] if edge["interior"]]
    reference = "reference_speakers_inside_word_by_60_ms"
    counts = {"total": len(scored), "reference": sum(bool(edge[reference]) for edge in scored), "detectors": {}}
    for threshold, padding in VARIANTS:
        detector = f"{threshold}/{padding}"
        counts["detectors"][detector] = {
            "reference_detected": sum(bool(e[reference]) and e["vad"][detector] for e in scored),
            "flagged_without_reference_match": sum(not e[reference] and e["vad"][detector] for e in scored),
        }
    report = {"counts": counts, "meetings": data, "model": model.identity()}
    (output / "edge-qualification.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(counts), flush=True)


if __name__ == "__main__":
    main()
