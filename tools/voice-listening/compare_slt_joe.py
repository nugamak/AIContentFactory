"""Prepare a blind English listening sheet from qualified SLT and Piper Joe takes."""
import argparse
import hashlib
import json
import secrets
import subprocess
import tempfile
import wave
from pathlib import Path

from ballot import SLT_JOE, build, prompt_rows, read_wav
from match_levels import match_pairs, samples


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def normalize_format(ffmpeg, path, output, record, rate, frames):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != record["wav_sha256"] or rate != record["sample_rate"]:
        raise ValueError(f"WAV differs from the synthesis receipt for {path.name}")
    with wave.open(str(path)) as track:
        if (track.getnframes(), track.getframerate(), track.getsampwidth(), track.getnchannels()) != (frames, rate, 2, 1):
            raise ValueError(f"Unexpected source format for {path.name}")
        if not 0 < frames <= 15 * rate:
            raise ValueError(f"Unexpected source duration for {path.name}")
    subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-i", path, "-map", "0:a:0", "-map_metadata", "-1",
                    "-c:a", "pcm_s16le", "-ar", "22050", "-fflags", "+bitexact", "-flags:a", "+bitexact", output],
                   check=True, timeout=60)
    if abs(samples(read_wav(output)) - frames * 22050 / rate) > 1:
        raise ValueError(f"Resampling changed the duration of {path.name}")
    return digest


def prepare(ffmpeg, slt, piper, destination, seed):
    if destination.exists():
        raise FileExistsError(destination)
    english = prompt_rows(("en",))
    receipt = read_json(slt / "receipt.json")
    if receipt["voice"] != "Slt" or read_json(piper / "prompts.json") != prompt_rows(("ru", "en")):
        raise ValueError("Expected the SLT and bilingual Piper reference corpora")
    destination.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp)
        audio = stage / "pcm"
        audio.mkdir()
        (audio / "prompts.json").write_text(json.dumps(english), encoding="utf-8")
        input_hashes = {}
        for row in english:
            ident = row["id"]
            slt_record = receipt["samples"][ident]
            joe_record = read_json(piper / f"{ident}-piper.alignment.json")
            if slt_record["prompt"] != row["prompt"] or joe_record["voice"] != "en_US-joe-medium":
                raise ValueError(f"Wrong text or voice for {ident}")
            for name, path, record, rate, frames in (
                ("slt", slt / f"{ident}.wav", slt_record, 24000, slt_record["frames"]),
                ("joe", piper / f"{ident}-piper.wav", joe_record, 22050, joe_record["sample_count"]),
            ):
                output = audio / f"{ident}-{name}.wav"
                input_hashes[output.name] = normalize_format(ffmpeg, path, output, record, rate, frames)
        matched = stage / "matched"
        levels = match_pairs(ffmpeg, audio, matched, engines=SLT_JOE, languages=("en",))
        packet_dir = stage / "sheet"
        packet = build(matched, packet_dir, seed, engines=SLT_JOE, languages=("en",))
        for name, row in levels.items():
            row["source_wav_sha256"] = input_hashes[name]
        (packet_dir / "levels.json").write_text(json.dumps(levels, indent=2) + "\n", encoding="utf-8")
        packet_dir.rename(destination)
    return packet


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("slt", type=Path)
    parser.add_argument("piper", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--ffmpeg", type=Path, required=True)
    parser.add_argument("--seed", type=int, help="Reuse a previous side order for reproduction")
    args = parser.parse_args()
    print(prepare(args.ffmpeg, args.slt, args.piper, args.destination,
                  args.seed if args.seed is not None else secrets.randbits(64)))
