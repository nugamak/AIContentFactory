"""Assemble timed Piper narration or verify an existing concatenation of the same takes."""
import argparse
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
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


def silence_samples(rate, pause_ms):
    samples, remainder = divmod(rate * pause_ms, 1000)
    if remainder:
        raise ValueError("The chosen silence must span an integer number of samples")
    return samples


def join(target, parts, pause_ms):
    if not parts or pause_ms < 0:
        raise ValueError("Supply at least one take and a nonnegative pause")
    rate, target_pcm, target_digest = read_pcm(target)
    pause_samples = silence_samples(rate, pause_ms)
    phones = []
    position = 0
    voice = None
    for part in parts:
        packet = json.loads(part.with_suffix(".alignment.json").read_bytes())
        part_rate, pcm, part_digest = read_pcm(part)
        if (packet.get("version") != 1 or packet["wav_sha256"] != part_digest
                or part_rate != rate or packet["sample_rate"] != rate or packet["sample_count"]*2 != len(pcm)):
            raise ValueError(f"Source digest or sample clock mismatch in {part.name}")
        if not isinstance(packet.get("voice"), str) or not packet["voice"].strip():
            raise ValueError(f"Missing source voice in {part.name}")
        if voice is not None and packet["voice"] != voice:
            raise ValueError("Source takes must share a voice")
        voice = packet["voice"]
        spans = packet["phonemes"]
        if (not spans or any(not isinstance(phone, str) or not phone or type(n) is not int or n < 0
                             for phone, n in spans) or sum(n for _, n in spans)*2 != len(pcm)):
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


def compose(directory, parts, pause_ms):
    """Create the WAV and timing file together for a 15-second Daily assembly."""
    if directory.exists():
        raise FileExistsError(directory)
    if not parts or pause_ms < 0:
        raise ValueError("Supply at least one take and a nonnegative pause")
    signal = bytearray()
    rate = None
    for part in parts:
        part_rate, pcm, _ = read_pcm(part)
        if rate is None:
            rate = part_rate
            if not 8000 <= rate <= 96000:
                raise ValueError("Daily narration requires a sample rate from 8 to 96 kHz")
            pause_samples = silence_samples(rate, pause_ms)
        if part_rate != rate:
            raise ValueError(f"Sample rate differs in {part.name}")
        if len(signal) + len(pcm) + 2 * pause_samples > 2 * 15 * rate:
            raise ValueError("Daily narration including pauses exceeds 15 seconds")
        signal.extend(pcm)
        signal.extend(bytes(2 * pause_samples))
    if not signal:
        raise ValueError("Daily narration requires at least one sample")
    with TemporaryDirectory(dir=directory.parent) as temp:
        stage = Path(temp) / "assembled"
        stage.mkdir()
        target = stage / "narration.wav"
        with wave.open(str(target), "wb") as track:
            track.setparams((1, 2, rate, 0, "NONE", "not compressed"))
            track.writeframes(signal)
        packet = join(target, parts, pause_ms)
        target.with_suffix(".alignment.json").write_text(json.dumps(packet, ensure_ascii=False), encoding="utf-8")
        stage.rename(directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path, help="existing joined WAV, or a new directory with --create")
    parser.add_argument("parts", type=Path, nargs="+")
    parser.add_argument("--pause-ms", type=int, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path, help="write the verified timing for an existing WAV")
    mode.add_argument("--create", action="store_true", help="create narration.wav and narration.alignment.json together")
    args = parser.parse_args()
    if args.create:
        compose(args.target, args.parts, args.pause_ms)
        return
    packet = join(args.target, args.parts, args.pause_ms)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(packet, file, ensure_ascii=False)


if __name__ == "__main__":
    main()
