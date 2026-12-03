"""Extract selected whole words from an SLT take within an operator's duration limits."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile
import wave

from rhvoice_slt import captions


def choose_span(row, first, last, min_ms, max_ms):
    """Return a half-open interval of PCM samples, or None when the words cannot fit."""
    starts, ends = row["word_starts"], row["word_ends"]
    if not 1 <= first <= last <= len(starts) or not 0 < min_ms <= max_ms:
        raise ValueError("Check the word indices and duration limits")
    rate = row["sample_rate"]
    start, end = starts[first - 1][2], ends[last - 1][2]
    previous = ends[first - 2][2] if first > 1 else 0
    following = starts[last][2] if last < len(starts) else row["frames"]
    # OpenShorts uses half of each silence, capped at 350/450 ms.
    # See licenses/OpenShorts-MIT.txt. Keep strict bounds on the selected words.
    lead = min(rate * 350 // 1000, start - previous)
    tail = min(rate * 450 // 1000, following - end)
    preferred_lead = min(lead, (start - previous) // 2) if first > 1 else lead
    preferred_tail = min(tail, (following - end) // 2) if last < len(starts) else tail
    spoken = end - start
    if spoken <= 0:
        return None
    minimum = max(spoken, (rate * min_ms + 999) // 1000)
    maximum = min(spoken + lead + tail, rate * max_ms // 1000)
    if minimum > maximum:
        return None
    duration = max(minimum, min(maximum, spoken + preferred_lead + preferred_tail))
    padding = duration - spoken
    actual_lead = max(padding - tail, min(lead, padding, preferred_lead))
    return start - actual_lead, start - actual_lead + duration


def extract(take, item, output, first, last, min_ms, max_ms):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", item):
        raise ValueError("Expected a single take name")
    if output.exists():
        raise FileExistsError(output)
    receipt = json.loads((take / "receipt.json").read_bytes())
    row = receipt["samples"][item]
    starts, ends = row["word_starts"], row["word_ends"]
    rate, count, text = row["sample_rate"], row["frames"], row["prompt"]
    if receipt["voice"] != "Slt" or rate != 24000:
        raise ValueError("Expected native English SLT timing")
    captions(text, starts, ends, rate, count)
    source = take / f"{item}.wav"
    with source.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != row["wav_sha256"]:
            raise ValueError("The narration differs from the timing receipt")
        stream.seek(0)
        with wave.open(stream) as wav:
            if (wav.getframerate(), wav.getnframes(), wav.getsampwidth(), wav.getnchannels()) != (rate, count, 2, 1):
                raise ValueError("Native PCM clock differs from the receipt")
            span = choose_span(row, first, last, min_ms, max_ms)
            if span is None:
                raise ValueError("The selected complete words and adjacent silence cannot fit this duration")
            a, b = span
            wav.setpos(a)
            pcm = wav.readframes(b - a)
    if len(pcm) != (b - a) * 2:
        raise ValueError("Truncated source PCM")
    base = starts[first - 1][0]
    last_pos, last_length, _ = ends[last - 1]
    phrase = text[base:last_pos + last_length]

    def relative(events):
        return [[pos - base, length, sample - a] for pos, length, sample in events[first - 1:last]]

    excerpt = {"prompt": phrase, "sample_rate": rate, "frames": b - a,
               "word_starts": relative(starts), "word_ends": relative(ends)}
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        dest = Path(temp) / "take"
        dest.mkdir()
        with wave.open(str(dest / "line.wav"), "wb") as track:
            track.setparams((1, 2, rate, 0, "NONE", "not compressed"))
            track.writeframes(pcm)
        for fmt in ("vtt", "srt"):
            content = captions(phrase, excerpt["word_starts"], excerpt["word_ends"], rate, b - a, format=fmt)
            (dest / f"line.{fmt}").write_bytes(content.encode("utf-8"))
        for fmt in ("wav", "vtt", "srt"):
            excerpt[f"{fmt}_sha256"] = hashlib.sha256((dest / f"line.{fmt}").read_bytes()).hexdigest()
        report = {"voice": receipt["voice"], "version": receipt["version"], "samples": {"line": excerpt},
                  "source": {"wav_sha256": row["wav_sha256"], "sample_range": [a, b],
                             "word_range": [first, last], "duration_range_ms": [min_ms, max_ms]}}
        (dest / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        dest.rename(output)
    return report["source"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("take", type=Path)
    parser.add_argument("item")
    parser.add_argument("output", type=Path)
    for opt in ("first-word", "last-word", "min-ms", "max-ms"):
        parser.add_argument(f"--{opt}", type=int, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(extract(args.take, args.item, args.output, args.first_word, args.last_word,
                                 args.min_ms, args.max_ms)))
    except ValueError as exc:
        parser.error(str(exc))
