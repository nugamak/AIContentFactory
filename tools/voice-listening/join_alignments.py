"""Bind Piper timings to an existing PCM concatenation with a fixed silence after each take."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import wave


def read_pcm(path):
    raw = path.read_bytes()
    with wave.open(io.BytesIO(raw), "rb") as wav:
        if wav.getnchannels() != 1 or wav.getsampwidth() != 2:
            raise ValueError(f"Expected mono 16-bit PCM in {path.name}")
        frames = wav.getnframes()
        data = wav.readframes(frames)
        if len(data) != 2*frames:
            raise ValueError(f"Truncated PCM in {path.name}")
        return wav.getframerate(), data, hashlib.sha256(raw).hexdigest()


def join(target, parts, pause_ms):
    if not parts or pause_ms < 0:
        raise ValueError("Supply at least one take and a nonnegative pause")
    rate, target_pcm, target_digest = read_pcm(target)
    pause_samples, remainder = divmod(rate*pause_ms, 1000)
    if remainder:
        raise ValueError("The chosen silence must span an integer number of samples")
    phones = []
    position = 0
    voice = None
    for part in parts:
        packet = json.loads(part.with_suffix(".alignment.json").read_bytes())
        part_rate, pcm, part_digest = read_pcm(part)
        if (packet.get("version") != 1 or packet["wav_sha256"] != part_digest
                or part_rate != rate or packet["sample_rate"] != rate or packet["sample_count"]*2 != len(pcm)):
            raise ValueError(f"Source digest or sample clock mismatch in {part.name}")
        if voice is not None and packet["voice"] != voice:
            raise ValueError("Source takes must share a voice")
        voice = packet["voice"]
        spans = packet["phonemes"]
        if not spans or any(type(n) is not int or n < 0 for _, n in spans) or sum(n for _, n in spans)*2 != len(pcm):
            raise ValueError(f"Incomplete source timing in {part.name}")
        if not target_pcm.startswith(pcm, position):
            raise ValueError(f"Joined PCM differs at {part.name}")
        position += len(pcm)
        silence_end = position + 2*pause_samples
        if silence_end > len(target_pcm) or any(target_pcm[position:silence_end]):
            raise ValueError(f"Expected silence after {part.name}")
        position = silence_end
        phones.extend(spans)
        if pause_samples:
            phones.append(["sil", pause_samples])
    if position != len(target_pcm):
        raise ValueError("Joined WAV contains additional samples")
    return {"version":1, "voice":voice, "wav_sha256":target_digest,
            "sample_rate":rate, "sample_count":len(target_pcm)//2, "phonemes":phones}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("joined_wav", type=Path)
    parser.add_argument("parts", type=Path, nargs="+")
    parser.add_argument("--pause-ms", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    packet = join(args.joined_wav, args.parts, args.pause_ms)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(packet, file, ensure_ascii=False)


if __name__ == "__main__":
    main()
