"""Measure six isolated eSpeak vowels/consonants against Rhubarb's own basic shape mapping."""
import argparse
from array import array
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import wave

# eSpeak en-us mnemonics, ARPAbet phone and the basic shape in Rhubarb animationRules.cpp.
CONTROLS = (("m", "M", "A"), ("i:", "IY", "B"), ("E", "EH", "C"),
            ("A:", "AA", "D"), ("O:", "AO", "E"), ("u:", "UW", "F"))


def active_samples(pcm, rate):
    samples = array("h")
    samples.frombytes(pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    block = rate // 100
    energy = [sum(x*x for x in samples[i:i+block])/len(samples[i:i+block])
              for i in range(0, len(samples), block)]
    # Retain acoustic activity down to 5% of the loudest 10 ms block's RMS.
    threshold = max(energy, default=0)*0.05**2
    active = [i for i, value in enumerate(energy) if value > threshold]
    if not active:
        raise ValueError("The synthesizer produced silence")
    return pcm[2*block*active[0]:2*block*(active[-1]+1)]


def run(espeak, rhubarb, directory):
    phrase = bytearray()
    regions = []
    rate = 22050
    for mnemonic, phone, expected in CONTROLS:
        path = directory/f"{phone}.wav"
        subprocess.run([espeak, "-v", "en-us", "-s", "100", "-p", "50", "-w", path, f"[[{mnemonic}]]"],
                       check=True, timeout=15)
        with wave.open(str(path), "rb") as wav:
            if wav.getframerate() != rate or wav.getsampwidth() != 2 or wav.getnchannels() != 1:
                raise ValueError("Expected 22.05 kHz mono 16-bit eSpeak output")
            pcm = active_samples(wav.readframes(wav.getnframes()), rate)
        phrase.extend(bytes(rate))  # 500 ms of mono 16-bit silence.
        start = len(phrase)//2
        phrase.extend(pcm)
        regions.append((phone, expected, start, len(phrase)//2))
    phrase.extend(bytes(rate))
    input_path = directory/"phones.wav"
    with wave.open(str(input_path), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(phrase)
    output = directory/"shapes.json"
    subprocess.run([rhubarb, "-r", "phonetic", "--threads", "1", "--extendedShapes", "X", "-f", "json",
                    "-q", "-o", output, input_path], check=True, timeout=45)
    cues = json.loads(output.read_bytes())["mouthCues"]
    results = []
    for phone, expected, start, end in regions:
        # Score the central half of the active signal, giving equal weight to each 10 ms bin.
        counts = Counter()
        for cue in cues:
            for tick in range(round(100*cue["start"]), round(100*cue["end"])):
                centre = (tick+0.5)*rate/100
                if start+(end-start)/4 <= centre < end-(end-start)/4:
                    counts[cue["value"]] += 1
        if not counts:
            raise ValueError(f"No central bins for {phone}")
        results.append({"phone": phone, "expected": expected, "active_sample_range": [start, end],
                        "central_10ms_bins": dict(counts),
                        "unique_expected_majority": counts[expected] * 2 > sum(counts.values())})
    return {"wav_sha256": hashlib.sha256(input_path.read_bytes()).hexdigest(), "rate": rate, "results": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--espeak", required=True, type=Path)
    parser.add_argument("--rhubarb", required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        print(json.dumps(run(args.espeak.resolve(), args.rhubarb.resolve(), Path(temp)), indent=2))


if __name__ == "__main__":
    main()
