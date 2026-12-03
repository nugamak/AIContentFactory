"""Prepare copies of the ten listening pairs at equal within-pair integrated loudness."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import wave

from ballot import ENGINES, read_wav
from generate import PROMPTS


def integrated_lufs(ffmpeg, wav):
    log = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostats", "-i", wav, "-af",
         "aresample=48000,ebur128=framelog=verbose", "-f", "null", "-"],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace",
        check=True, timeout=60,
    ).stderr
    summary = log.rsplit("Summary:", 1)[-1]
    match = re.search(r"Integrated loudness:\s+I:\s*([-\d.]+) LUFS", summary)
    if not match or float(match[1]) <= -70:
        raise ValueError(f"No measurable integrated loudness for {wav.name}")
    return float(match[1])


def samples(raw):
    with wave.open(io.BytesIO(raw)) as stream:
        return stream.getnframes()


def match_pairs(ffmpeg, source, destination):
    if destination.exists():
        raise FileExistsError(destination)
    prompts = [{"id": f"{lang}-{i}", "prompt": prompt}
               for lang, lines in PROMPTS.items() for i, prompt in enumerate(lines, 1)]
    if json.loads((source / "prompts.json").read_text(encoding="utf-8")) != prompts:
        raise ValueError("Unexpected listening prompts")
    destination.parent.mkdir(exist_ok=True, parents=True)
    receipt = {}
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        output = Path(temp) / "matched"
        output.mkdir()
        shutil.copyfile(source / "prompts.json", output / "prompts.json")
        for row in prompts:
            paths = [source / f"{row['id']}-{engine}.wav" for engine in ENGINES]
            levels = [integrated_lufs(ffmpeg, path) for path in paths]
            target = min(levels)
            for path, before in zip(paths, levels):
                original = read_wav(path)
                matched = output / path.name
                gain = round(target - before, 1)
                if gain == 0:
                    matched.write_bytes(original)
                else:
                    subprocess.run(
                        [ffmpeg, "-v", "error", "-nostdin", "-i", path, "-map", "0:a:0",
                         "-map_metadata", "-1", "-af", f"volume={gain}dB", "-c:a", "pcm_s16le",
                         "-fflags", "+bitexact", "-flags:a", "+bitexact", matched],
                        check=True, timeout=60,
                    )
                final = read_wav(matched)
                after = integrated_lufs(ffmpeg, matched)
                if samples(original) != samples(final) or abs(after - target) > 0.201:
                    raise ValueError(f"Duration or matched loudness check failed for {path.name}")
                receipt[path.name] = {
                    "input_sha256": hashlib.sha256(original).hexdigest(),
                    "output_sha256": hashlib.sha256(final).hexdigest(), "samples": samples(final),
                    "input_lufs": before, "gain_db": gain, "output_lufs": after,
                }
        (output / "levels.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        output.rename(destination)
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--ffmpeg", required=True, type=Path)
    args = parser.parse_args()
    match_pairs(args.ffmpeg, args.source, args.destination)
