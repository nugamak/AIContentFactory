"""Run the pinned LiveTalking audio methods against a capture sink, without avatar weights."""
import argparse
import ast
import hashlib
import json
import logging
import subprocess
import tempfile
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from numpy.typing import NDArray
import resampy
import soundfile as sf

SOURCE_BLOB = "28c826ad92ad74f0b9eae3c4aade217f07b884a9"
CHUNK = 320


def load_ingress(path):
    raw = path.read_bytes()
    if hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest() != SOURCE_BLOB:
        raise ValueError("Selected source differs from the audited Git blob")
    module = ast.parse(raw, filename=str(path))
    avatar = next(node for node in module.body if isinstance(node, ast.ClassDef) and node.name == "BaseAvatar")
    needed = {"__create_bytes_stream", "put_audio_frame", "put_audio_file", "put_audio_filepath"}
    avatar.body = [node for node in avatar.body if isinstance(node, ast.FunctionDef) and node.name in needed]
    if {node.name for node in avatar.body} != needed:
        raise ValueError("Missing selected audio method")
    module.body = [avatar]
    namespace = {"np": np, "NDArray": NDArray, "BytesIO": BytesIO, "sf": sf, "resampy": resampy,
                 "logger": logging.getLogger("selected-audio")}
    exec(compile(module, str(path), "exec"), namespace)
    instance = namespace["BaseAvatar"]()
    instance.sample_rate, instance.chunk = 16000, CHUNK
    return instance


def capture(avatar, path):
    results = []
    for mode in ("bytes", "path"):
        frames, events = [], []
        def receive(frame, info):
            frames.append(frame.copy())
            if info.get("status"):
                events.append(info["status"])
        avatar.asr = SimpleNamespace(put_audio_frame=receive)
        if mode == "bytes":
            avatar.put_audio_file(path.read_bytes())
        else:
            avatar.put_audio_filepath(str(path))
        pcm = np.concatenate(frames) if frames else np.array([], dtype=np.float32)
        results.append({"frames": len(frames), "samples": len(pcm), "nonzero": int(np.count_nonzero(pcm)),
                        "events": events, "pcm_f32le_sha256": hashlib.sha256(pcm.astype("<f4").tobytes()).hexdigest()})
    if results[0] != results[1]:
        raise AssertionError("Bytes and file entry points diverged")
    return results[0]


def prepared_wav(ffmpeg, source, target):
    filters = "aformat=sample_rates=16000:channel_layouts=mono,apad=whole_len=640,asetnsamples=n=320:p=1"
    subprocess.run([str(ffmpeg), "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(source),
                    "-af", filters, "-c:a", "pcm_s16le", str(target)], check=True, timeout=30)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("wavs", type=Path, nargs="*")
    parser.add_argument("--ffmpeg", type=Path, help="Also test downmix, sample rate and end padding")
    args = parser.parse_args()
    avatar = load_ingress(args.source)
    cases, prepared = {}, {}
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "fixture.wav"
        for length in (319, 320, 321, 639, 640, 641):
            sf.write(path, np.full(length, 0.25), 16000, subtype="PCM_16")
            observed = capture(avatar, path)
            expected = length // CHUNK
            events = [] if not expected else ["end"] if expected == 1 else ["start", "end"]
            if (observed["samples"], observed["nonzero"], observed["events"]) != (expected * CHUNK, expected * CHUNK, events):
                raise AssertionError((length, observed))
            cases[str(length)] = observed
            if args.ffmpeg:
                target = path.with_name("prepared.wav")
                prepared_wav(args.ffmpeg, path, target)
                fixed = capture(avatar, target)
                samples, rate = sf.read(target)
                if (rate != 16000 or len(samples) != max(640, ((length+319)//320)*320)
                        or not np.all(samples[:length] == 0.25) or np.any(samples[length:])
                        or fixed["events"] != ["start", "end"] or fixed["nonzero"] != length):
                    raise AssertionError((length, fixed))
                prepared[str(length)] = fixed
        stereo = np.column_stack((np.zeros(640), np.full(640, 0.25)))
        sf.write(path, stereo, 16000, subtype="PCM_16")
        right = capture(avatar, path)
        if right["samples"] != 640 or right["nonzero"]:
            raise AssertionError(right)
        cases["right_only_stereo"] = right
        if args.ffmpeg:
            target = path.with_name("prepared.wav")
            prepared_wav(args.ffmpeg, path, target)
            fixed = capture(avatar, target)
            if fixed["nonzero"] != 640 or fixed["events"] != ["start", "end"]:
                raise AssertionError(fixed)
            prepared["right_only_stereo"] = fixed
    speech = {}
    for path in args.wavs:
        if path.name in speech:
            raise ValueError(f"Duplicate input name {path.name}")
        samples, rate = sf.read(path, dtype="float32")
        if samples.ndim != 1:
            raise ValueError("Speech fixtures must be mono")
        resampled = len(resampy.resample(samples, rate, 16000)) if rate != 16000 else len(samples)
        observed = capture(avatar, path)
        if not observed["nonzero"] or observed["samples"] != resampled // CHUNK * CHUNK:
            raise AssertionError((path, observed))
        speech[path.name] = {**observed, "input_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                             "input_rate": rate, "tail_samples": resampled - observed["samples"]}
    print(json.dumps({"source_blob": SOURCE_BLOB, "sample_rate": 16000, "chunk": CHUNK,
                      "matching_entry_points": ["bytes", "path"], "fixtures": cases, "ffmpeg_prepared": prepared, "speech": speech}, indent=2))


if __name__ == "__main__":
    main()
