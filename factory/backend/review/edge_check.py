"""Advisory SOURCE cut checks. Never edits the transcript, the clip or its master."""

from __future__ import annotations

import hashlib
import struct
import wave
from pathlib import Path
from typing import Any

from factory.backend.asr.audio import CHANNELS, SAMPLE_RATE, SAMPLE_WIDTH, sample_at, time_of_sample
from factory.backend.review import editdoc
from factory.backend.selection.transcript_view import TranscriptView

# Exploratory speech screen on S1 mono PCM. Require sustained signal across the gap.
BLOCK = SAMPLE_RATE // 25  # 40 ms
HOT = 823     # about -32 dBFS RMS
QUIET = 260   # about -42 dBFS RMS
MARGIN_US = 60_000
SEARCH_US = 8_000_000


def _levels(wav: wave.Wave_read, us: int) -> list[int]:
    """Three adjacent 40 ms blocks centered on the proposed cut, in PCM units."""
    start = sample_at(us) - BLOCK * 3 // 2
    if start < 0 or start + BLOCK * 3 > wav.getnframes():
        return []
    wav.setpos(start)
    samples = struct.unpack(f"<{3 * BLOCK}h", wav.readframes(3 * BLOCK))
    return [sum(x * x for x in samples[i:i + BLOCK]) // BLOCK for i in range(0, len(samples), BLOCK)]


def _inside(view: TranscriptView, us: int) -> int | None:
    return next((i for i, w in enumerate(view.words) if w.start_us < us < w.end_us), None)


def _options(view: TranscriptView, wav: wave.Wave_read, cut: dict, opening: bool,
             context: int, max_us: int) -> list[dict]:
    first, last = cut["first_word"], cut["last_word"]
    old = cut["start_us" if opening else "end_us"]
    result = []
    for step in range(1, context + 1):
        a, b = (first - step, last) if opening else (first, last + step)
        if a < 0 or b >= len(view.words):
            break
        word = view.words[a if opening else b]
        if view.halluc[word.seg]:
            break
        if word.end_us <= word.start_us:
            continue
        try:
            lo, hi = editdoc.derive_range(view, a, b)
        except editdoc.EditInvalid:
            continue
        when, fixed = (lo, hi == cut["end_us"]) if opening else (hi, lo == cut["start_us"])
        extension = old - when if opening else when - old
        if not fixed or extension > SEARCH_US or hi - lo > max_us:
            break
        if extension <= 0:
            continue
        if view.gaps[a if opening else b + 1] < 250_000 or _inside(view, when) is not None:
            continue
        energy = _levels(wav, when)
        if energy and max(energy) <= QUIET ** 2:
            result.append({"first_word": a, "last_word": b, "start_us": lo, "end_us": hi})
            if len(result) == 2:
                break
    return result


def inspect(view: TranscriptView, cut: dict, path: Path, sha256: str, *, context: int,
            max_us: int = editdoc.MAX_US) -> list[dict[str, Any]]:
    """One explicit read of the bound WAV. Check and sample the same handle. No audio leaves the backend."""
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != sha256:
            raise ValueError("Audio digest mismatch")
        stream.seek(0)
        with wave.open(stream, "rb") as wav:
            if ((wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getcomptype())
                    != (CHANNELS, SAMPLE_WIDTH, SAMPLE_RATE, "NONE")
                    or time_of_sample(wav.getnframes()) != view.duration_us):
                raise ValueError("Audio clock mismatch")
            findings = []
            for side in ("start", "end"):
                us = cut[side + "_us"]
                inside = _inside(view, us)
                if inside is None:
                    if not any(a + MARGIN_US <= us <= b - MARGIN_US for a, b in view.speech_us):
                        continue
                    energy = _levels(wav, us)
                    if not energy or min(energy) < HOT ** 2:
                        continue
                findings.append({"edge": side, "original_us": us, "word_index": inside,
                                 "reason": "WORD_INTERVAL" if inside is not None else "ACTIVE_GAP",
                                 "alternatives": _options(view, wav, cut, side == "start", context, max_us)})
            return findings
