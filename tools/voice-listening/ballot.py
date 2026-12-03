"""Build an offline blinded listening sheet or count one completed ballot."""
import argparse
import base64
import hashlib
import io
import json
import random
import secrets
import wave
from collections import Counter
from pathlib import Path
from generate import PROMPTS

AXES = ("naturalness", "intelligibility")
SIDES = ("A", "B")
ENGINES = ("espeak", "piper")
SLT_JOE = ("slt", "joe")
CHOICES = (*SIDES, "tie", "unsure")


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def packet_id(pairs):
    return hashlib.sha256(canonical(pairs)).hexdigest()


def read_wav(file):
    raw = file.read_bytes()
    with wave.open(io.BytesIO(raw)) as stream:
        if stream.getnchannels() != 1 or stream.getsampwidth() != 2 or stream.getframerate() != 22050:
            raise ValueError(f"Expected 22.05 kHz mono PCM16 in {file.name}")
        frames = stream.getnframes()
        data = stream.readframes(frames)
        if not 0 < frames <= 15 * 22050 or len(data) != frames * 2 or not any(data):
            raise ValueError(f"Invalid or silent WAV in {file.name}")
    return raw


def prompt_rows(languages):
    return [{"id": f"{lang}-{i}", "prompt": prompt}
            for lang in languages for i, prompt in enumerate(PROMPTS[lang], 1)]


def build(audio, destination, seed, *, engines=ENGINES, languages=("ru", "en")):
    rng = random.Random(seed)
    prompts = json.loads((audio / "prompts.json").read_text(encoding="utf-8"))
    if prompts != prompt_rows(languages):
        raise ValueError("Text or pair IDs differ from the selected comparison")
    sides = {}
    first = rng.choice(engines)
    for lang in languages:
        other = next(engine for engine in engines if engine != first)
        size = len(PROMPTS[lang])
        assignments = [first] * ((size + 1) // 2) + [other] * (size // 2)
        rng.shuffle(assignments)
        sides.update({f"{lang}-{i}": engine for i, engine in enumerate(assignments, 1)})
        first = other
    manifest, stimuli = [], []
    for row in prompts:
        ident = row["id"]
        mapping = dict(zip(SIDES, sorted(engines, key=lambda x: x != sides[ident])))
        digests, urls = {}, {}
        for side, engine in mapping.items():
            raw = read_wav(audio / f"{ident}-{engine}.wav")
            digests[side] = hashlib.sha256(raw).hexdigest()
            urls[side] = "data:audio/wav;base64," + base64.b64encode(raw).decode("ascii")
        manifest.append({**row, "sha256": digests, "engines": mapping})
        stimuli.append({**row, "audio": urls})
    packet = packet_id(manifest)
    key = {"packet": packet, "pairs": manifest}
    payload = json.dumps({"packet": packet, "pairs": stimuli}, ensure_ascii=False).replace("<", "\\u003c")
    html = Path(__file__).with_name("sheet.html").read_text(encoding="utf-8")
    destination.mkdir(parents=True, exist_ok=False)
    (destination / "listening.html").write_text(html.replace("PACKET_PAYLOAD", payload), encoding="utf-8")
    (destination / "scoring-key.json").write_text(json.dumps(key, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return packet


def score(key, ballot, *, criteria=AXES):
    pairs = key["pairs"]
    packet = packet_id(pairs)
    if packet != key["packet"] or ballot["packet"] != packet:
        raise ValueError("Ballot belongs to a different listening sheet")
    answers = ballot["answers"]
    if not isinstance(answers, dict) or set(answers) != {row["id"] for row in pairs}:
        raise ValueError("Expected one answer per pair")
    totals = {}
    for pair in pairs:
        ident = pair["id"]
        language = ident.split("-")[0]
        axes = answers[ident]
        if not isinstance(axes, dict) or set(axes) != set(criteria):
            raise ValueError(f"Missing or unexpected axis for {ident}")
        grouped = totals.setdefault(language, {axis: Counter() for axis in criteria})
        for axis in criteria:
            choice = axes[axis]
            if choice not in CHOICES:
                raise ValueError(f"Invalid choice for {ident}")
            grouped[axis][pair["engines"].get(choice, choice)] += 1
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    pack = subs.add_parser("build")
    pack.add_argument("audio", type=Path)
    pack.add_argument("destination", type=Path)
    pack.add_argument("--seed", type=int, default=None)
    tally = subs.add_parser("score")
    tally.add_argument("key", type=Path)
    tally.add_argument("ballot", type=Path)
    args = parser.parse_args()
    if args.action == "build":
        print(build(args.audio, args.destination, args.seed if args.seed is not None else secrets.randbits(64)))
    else:
        key, ballot = (json.loads(path.read_text(encoding="utf-8")) for path in (args.key, args.ballot))
        print(json.dumps(score(key, ballot), indent=2))


if __name__ == "__main__":
    main()
