"""Map the local Piper generator's aligned IPA tokens to Beacon's authored mouth shapes."""
from bisect import bisect_right
import hashlib
import json
import wave


# Beacon's six speech drawings. The optional G/H drawings are outside this rig.
SINGLE = {
    **dict.fromkeys(("p", "b", "m"), "A"),
    **dict.fromkeys(("i", "ɪ", "j", "t", "d", "s", "z", "ʃ", "ʒ", "f", "v", "θ", "ð", "ɹ",
                     "r", "l", "ɭ", "n", "ŋ", "k", "ɡ", "h", "x", "ᵻ"), "B"),
    **dict.fromkeys(("e", "ɛ", "æ", "ə"), "C"),
    **dict.fromkeys(("a", "ɑ", "ʌ", "ɐ"), "D"),
    **dict.fromkeys(("o", "ɔ", "ɵ", "ɚ", "ɜ"), "E"),
    **dict.fromkeys(("u", "ʊ", "w", "y"), "F"),
    **dict.fromkeys(("^", "$", ".", "!", "?", ",", "sil"), "X"),
}
DIPHTHONG = {"aɪ": ("D", "B"), "aʊ": ("D", "F"), "eɪ": ("C", "B"), "oʊ": ("E", "F")}
PREFIX = {"ˈ", "ˌ"}
SUFFIX = {"ː", "ʲ"}


def sample_packet(packet, wav_sha256, sample_rate, sample_count, frame_count):
    if (packet.get("version") != 1 or packet.get("wav_sha256") != wav_sha256 or
            packet.get("sample_rate") != sample_rate or packet.get("sample_count") != sample_count):
        raise ValueError("Piper alignment does not identify this WAV and sample clock")
    if sample_rate <= 0 or sample_count <= 0 or sample_count*24 > frame_count*sample_rate:
        raise ValueError("Piper audio does not fit the take")
    phones = packet["phonemes"]
    ends, shapes = [], []
    cursor, last = 0, "X"
    pending_stress = 0
    for phone, length in phones:
        if not isinstance(phone, str) or type(length) is not int or length < 0:
            raise ValueError("Invalid aligned token")
        if phone in PREFIX:
            pending_stress += length
            continue
        if phone in SUFFIX or phone == " ":
            first = last
        elif phone in DIPHTHONG:
            first = DIPHTHONG[phone][0]
        elif phone in SINGLE:
            first = SINGLE[phone]
        else:
            raise ValueError(f"No authored Beacon shape for Piper token {phone!r}")
        # Stress prefixes open towards the next phone. Length marks and word spaces hold the preceding shape.
        cursor += pending_stress
        pending_stress = 0
        if phone in DIPHTHONG:
            ends.append(24*(cursor + length//2))
            shapes.append(first)
            last = DIPHTHONG[phone][1]
        else:
            last = first
        cursor += length
        ends.append(24*cursor)
        shapes.append(last)
    if pending_stress or cursor != sample_count:
        raise ValueError("Piper spans do not cover the WAV")
    shapes.append("X")
    return [shapes[bisect_right(ends, frame*sample_rate)] for frame in range(frame_count)]


def contact_events(phones, rate, phone_shapes):
    """Choose display frames on the native sample clock, retaining sub-frame contacts."""
    cursor = 0
    for phone, length in phones:
        start = cursor
        cursor += length
        if not length or phone not in phone_shapes:
            continue
        left, right = 24 * start, 24 * cursor
        touched = range(left // rate, (right + rate - 1) // rate)
        # Match the existing frame-start clock. A short native phone can fit
        # wholly between samples; retain it on the frame it occupies most.
        frames = [f for f in touched if left <= f*rate < right]
        if not frames:
            frames = [max(touched, key=lambda f: min(right, (f+1)*rate) - max(left, f*rate))]
        yield phone, start, cursor, frames


def read_track(path, audio, wav_sha256, count, *, phone_shapes=None):
    with wave.open(str(audio), "rb") as wav:
        if wav.getnchannels() != 1 or wav.getsampwidth() != 2:
            raise ValueError("Expected the aligned mono 16-bit Piper WAV")
        samples, rate = wav.getnframes(), wav.getframerate()
        if len(wav.readframes(samples)) != samples*2:
            raise ValueError("Truncated aligned WAV")
    raw = path.read_bytes()
    packet = json.loads(raw)
    shapes = sample_packet(packet, wav_sha256, rate, samples, count)
    if phone_shapes:
        # A display frame can straddle two short contacts. Give it to the longer overlap.
        covered = {}
        for phone, start, end, frames in contact_events(packet["phonemes"], rate, phone_shapes):
            for frame in frames:
                overlap = min(24*end, (frame+1)*rate) - max(24*start, frame*rate)
                if overlap > covered.get(frame, 0):
                    shapes[frame] = phone_shapes[phone]
                    covered[frame] = overlap
    return shapes, {"voice": packet["voice"], "alignment_sha256": hashlib.sha256(raw).hexdigest(),
                    "native_token_count": len(packet["phonemes"]),
                    "sample_rate": rate, "sample_count": samples}
