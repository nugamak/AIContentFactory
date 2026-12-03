"""Compare Rhubarb cues with the centre of selected Piper phoneme spans on the exact same WAV."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import wave

# Single-shape rules for these IPA phones in the measured Rhubarb basic vocabulary.
REFERENCE = {"m": "A", "i": "B", "ɪ": "B", "ɛ": "C", "æ": "C", "ɑ": "D", "ɔ": "E", "u": "F", "ʊ": "F"}


def evaluate(folder, binary):
    result = {}
    with tempfile.TemporaryDirectory() as work:
        for language in ("ru", "en"):
            by_shape = {shape: Counter() for shape in "ABCDEF"}
            totals = Counter()
            for index in range(1, 6):
                audio = folder/f"{language}-{index}-piper.wav"
                alignment = json.loads(audio.with_suffix(".alignment.json").read_bytes())
                if hashlib.sha256(audio.read_bytes()).hexdigest() != alignment["wav_sha256"]:
                    raise ValueError(f"WAV differs from its alignment: {audio.name}")
                with wave.open(str(audio), "rb") as wav:
                    count, rate = wav.getnframes(), wav.getframerate()
                if (count, rate) != (alignment["sample_count"], alignment["sample_rate"]):
                    raise ValueError("Invalid sample clock")
                output = Path(work)/f"{language}-{index}.json"
                subprocess.run([binary, "-r", "phonetic", "--threads", "1", "--extendedShapes", "X", "-f", "json",
                                "-q", "-o", output, audio], check=True, timeout=60)
                labels = []
                for cue in json.loads(output.read_bytes())["mouthCues"]:
                    start, end = round(cue["start"]*100), round(cue["end"]*100)
                    if start != len(labels) or end <= start:
                        raise ValueError("Discontinuous cue sequence")
                    labels.extend([cue["value"]] * (end-start))
                sample = 0
                for phone, length in alignment["phonemes"]:
                    shape = REFERENCE.get(phone)
                    if shape and length > 0:
                        # Keep 10 ms bin centres between 25% and 75% of the native token's sample span.
                        first = sample + length/4
                        last = sample + 3*length/4
                        coverage = Counter(label for tick, label in enumerate(labels)
                                           if first <= (tick+.5)*rate/100 < last)
                        bins = sum(coverage.values())
                        if bins:
                            totals["scored_spans"] += 1
                            totals["matching_majorities"] += int(2*coverage[shape] > bins)
                            totals["scored_bins"] += bins
                            totals["matching_bins"] += coverage[shape]
                            by_shape[shape].update(coverage)
                    sample += length
                if sample != count:
                    raise ValueError("Incomplete native alignment")
            result[language] = {**totals, "observed_bins_by_expected_shape": by_shape}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--rhubarb", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.folder.resolve(), args.rhubarb.resolve()), indent=2))
