"""Compare offline ASR word timings with RHVoice's sample-indexed word events."""
import argparse
from collections import Counter
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path
from statistics import median
import sys
import wave


ROOT = Path(__file__).resolve().parents[2]
PADDING_MS = (0, 500)


def lexical(word):
    return "".join(char for char in word.casefold() if char.isalnum())


def align(reference, observed):
    """Minimum unit-cost word edits, preferring diagonal then deletion for equal costs."""
    ref = [lexical(item[0]) for item in reference]
    obs = [lexical(item[0]) for item in observed]
    if not all(ref + obs):
        raise ValueError("Expected a lexical token at each timed word")
    costs = [list(range(len(obs) + 1))]
    for i, original in enumerate(ref, 1):
        row = [i]
        for j, returned in enumerate(obs, 1):
            row.append(min(costs[-1][j-1] + (original != returned), costs[-1][j] + 1, row[-1] + 1))
        costs.append(row)
    i, j = len(ref), len(obs)
    steps = []
    while i or j:
        equal = bool(i and j and ref[i-1] == obs[j-1])
        if i and j and costs[i][j] == costs[i-1][j-1] + (not equal):
            i, j = i-1, j-1
            steps.append(("equal" if equal else "substitution", i, j))
        elif i and costs[i][j] == costs[i-1][j] + 1:
            i -= 1
            steps.append(("deletion", i, None))
        else:
            j -= 1
            steps.append(("insertion", None, j))
    return list(reversed(steps))


def error_summary(errors):
    if not errors:
        return None
    absolute = sorted(abs(error) for error in errors)
    return {"median_signed_ms": median(errors), "median_absolute_ms": median(absolute),
            "p95_absolute_ms": absolute[math.ceil(.95 * len(absolute)) - 1], "max_absolute_ms": absolute[-1],
            "within_one_frame_24fps": sum(value * 24 <= 1000 for value in absolute)}


def score(packet):
    summary = {}
    for pad in PADDING_MS:
        counts = Counter()
        starts, ends, mismatches = [], [], []
        for name, line in packet["lines"].items():
            native = line["native_ms"]
            observed = line["asr_ms"][str(pad)]
            for op, i, j in align(native, observed):
                counts[op] += 1
                if op == "equal":
                    starts.append(observed[j][1] - (native[i][1] + pad))
                    ends.append(observed[j][2] - (native[i][2] + pad))
                else:
                    mismatches.append([name, op, native[i][0] if i is not None else None,
                                       observed[j][0] if j is not None else None])
        size = counts["equal"] + counts["deletion"] + counts["substitution"]
        edits = sum(counts[op] for op in ("deletion", "substitution", "insertion"))
        summary[str(pad)] = {"reference_words": size, "matched": len(starts), "word_edits": edits,
                             "wer": round(edits / size, 4) if size else None, "mismatches": mismatches,
                             "onset": error_summary(starts), "offset": error_summary(ends),
                             "both_within_one_frame_24fps": sum(max(abs(a), abs(b))*24 <= 1000
                                                                for a, b in zip(starts, ends, strict=True))}
    return summary


def capture(receipt, model_store, factory):
    sys.path.insert(0, str(ROOT))
    from rhvoice_slt import PROMPTS, captions
    from factory.backend.asr.config import asr_config
    from factory.backend.asr.faster_whisper_backend import EngineSpec, import_runtime, open_backend
    from factory.backend.asr.models import validate_local_model
    from factory.backend.asr.words import sanitize_segments

    cfg = asr_config(ROOT / "configs")
    profile = cfg.profiles[cfg.defaults.cpu]
    model = validate_local_model(profile.model, cfg.models[profile.model], model_store)
    runtime = import_runtime("CPU")
    if factory:
        seed = cfg.decode.seed
        engine = open_backend(EngineSpec(model, "CPU", profile.compute_type, 4, seed), runtime=runtime)
        engine.load()
        decode = cfg.decode_options()
        options = dict(**asdict(decode), language="en", min_word_ms=cfg.ar1.min_word_ms)

        def transcribe(samples):
            main = engine.transcribe(samples, decode, language="en", on_segment=lambda _: None)
            segments, _ = sanitize_segments(main.segments, duration_us=round(len(samples)*1_000_000/16000),
                                            min_word_us=cfg.ar1.min_word_ms*1000)
            return [[word.text.strip(), round(word.start_us/1000), round(word.end_us/1000)]
                    for segment in segments for word in segment.words]
    else:
        seed = 42
        runtime.ctranslate2.set_random_seed(seed)
        engine = runtime.faster_whisper.WhisperModel(str(model.directory), device="cpu", compute_type=profile.compute_type,
                                                    cpu_threads=4, num_workers=1, local_files_only=True)
        options = dict(beam_size=5, temperature=0, language="en", word_timestamps=True, vad_filter=False,
                       condition_on_previous_text=False)

        def transcribe(samples):
            segments, _ = engine.transcribe(samples, **options)
            return [[word.word.strip(), round(word.start*1000), round(word.end*1000)]
                    for segment in segments for word in segment.words]
    source = json.loads(receipt.read_bytes())
    lines = {}
    for index, prompt in enumerate(PROMPTS["en"], 1):
        name = f"en-{index}"
        native = source["samples"][name]
        wav = receipt.parent / f"{name}.wav"
        digest = hashlib.sha256(wav.read_bytes()).hexdigest()
        rate = native["sample_rate"]
        with wave.open(str(wav), "rb") as track:
            if (track.getnframes(), track.getframerate(), digest) != (native["frames"], rate, native["wav_sha256"]):
                raise ValueError(f"{name} has a different waveform from the native callback receipt")
        begin, end = native["word_starts"], native["word_ends"]
        captions(prompt, begin, end, rate, native["frames"])
        words = [[prompt[pos:pos+n], round(start*1000/rate), round(stop*1000/rate)]
                 for (pos, n, start), (_, _, stop) in zip(begin, end, strict=True)]
        audio = runtime.faster_whisper.decode_audio(str(wav), sampling_rate=16000)
        decoded = {}
        for pad in PADDING_MS:
            samples = runtime.numpy.pad(audio, (pad*16, 0)) if pad else audio
            decoded[str(pad)] = transcribe(samples)
        lines[name] = {"wav_sha256": digest, "prompt": prompt, "native_ms": words, "asr_ms": decoded}
    return {"reference": {"voice": source["voice"], "version": source["version"]}, "model": model.identity(),
            "runtime": runtime.versions, "compute_type": profile.compute_type, "cpu_threads": 4, "seed": seed,
            "options": options, "lines": lines}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("capture")
    run.add_argument("receipt", type=Path)
    run.add_argument("model_store", type=Path)
    run.add_argument("output", type=Path)
    run.add_argument("--factory", action="store_true", help="Use the configured CPU main pass and AR-1 word repair")
    rescore = commands.add_parser("score")
    rescore.add_argument("packet", type=Path)
    args = parser.parse_args()
    if args.command == "capture":
        packet = capture(args.receipt, args.model_store, args.factory)
        with args.output.open("x", encoding="utf-8", newline="\n") as target:
            target.write(json.dumps(packet, ensure_ascii=False, indent=2) + "\n")
    else:
        packet = json.loads(args.packet.read_bytes())
    print(json.dumps(score(packet), indent=2))
