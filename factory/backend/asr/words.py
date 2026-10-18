"""Word timestamp post-processing (AR-1) and the hallucination review guard (S1 plan §7.4). Pure logic.

``sanitize_segments`` makes the words of a transcript safe to persist and to build clip ranges from:
word starts never decrease, ``start <= end``, a word shorter than the configured minimum is extended only
into free room, and nothing is ever moved across a neighbouring word or segment boundary. A word that
cannot be fixed keeps its original (possibly zero) duration and is flagged. Output is deterministic.

``flag_hallucinations`` only adds flags. Flagged text stays visible and editable; it is excluded from
candidate opening and closing cues (``cue_eligible``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from factory.backend.asr.config import Hallucination
from factory.backend.asr.types import SanitiseReport, Segment, Word

FLAG_TIMESTAMP_FIXED = "TIMESTAMP_FIXED"
FLAG_OVERLAP_TRIMMED = "OVERLAP_TRIMMED"
FLAG_EXTENDED = "EXTENDED"
FLAG_SHORT_WORD = "SHORT_WORD"
FLAG_HALLUCINATION = "HALLUCINATION_SUSPECT"
FLAG_PHRASE = "HALLUCINATION_PHRASE"
FLAG_TAIL = "HALLUCINATION_TAIL"
FLAG_RECOVERED = "RECOVERED"                  # the segment came from a G12 re-transcription
WORD_FLAGS = frozenset({FLAG_TIMESTAMP_FIXED, FLAG_OVERLAP_TRIMMED, FLAG_EXTENDED, FLAG_SHORT_WORD, FLAG_RECOVERED})
SEGMENT_FLAGS = frozenset({FLAG_HALLUCINATION, FLAG_PHRASE, FLAG_TAIL, FLAG_RECOVERED})


@dataclass
class _W:
    seg: int
    start: int
    end: int
    text: str
    prob: float | None
    flags: list[str]


def _flag(w: _W, flag: str) -> None:
    if flag not in w.flags:
        w.flags.append(flag)


def sanitize_segments(segments: tuple[Segment, ...] | list[Segment], *, duration_us: int | None,
                      min_word_us: int) -> tuple[tuple[Segment, ...], SanitiseReport]:
    report = SanitiseReport()
    ordered = sorted(segments, key=lambda s: (s.start_us, s.end_us, s.id))
    flat: list[_W] = []
    for index, seg in enumerate(ordered):
        for word in seg.words:
            report.words_in += 1
            text = word.text.strip()
            if not text:
                report.dropped_empty += 1
                continue
            start, end = max(0, word.start_us), max(0, word.end_us)
            if duration_us is not None:
                start, end = min(start, duration_us), min(end, duration_us)
            flat.append(_W(index, start, end, text, word.probability, list(word.flags)))

    # 1. order: start <= end, then non-decreasing starts over the whole transcript.
    previous_start = 0
    for w in flat:
        fixed = False
        if w.end < w.start:
            w.end, fixed = w.start, True
        if w.start < previous_start:
            w.start, fixed = previous_start, True
            w.end = max(w.end, w.start)
        if fixed:
            _flag(w, FLAG_TIMESTAMP_FIXED)
            report.order_fixed += 1
        previous_start = w.start

    # 2. overlap with the next word, then the minimum duration, only into free room.
    for i, w in enumerate(flat):
        following = flat[i + 1] if i + 1 < len(flat) else None
        if following is not None and w.end > following.start:
            w.end = max(w.start, following.start)
            _flag(w, FLAG_OVERLAP_TRIMMED)
            report.overlap_trimmed += 1
        if w.end - w.start < min_word_us:
            seg_end = max(ordered[w.seg].end_us, w.end)           # the segment boundary is never crossed
            if following is None:
                limit = seg_end
            elif following.seg == w.seg:
                limit = following.start
            else:
                limit = min(following.start, seg_end)
            if duration_us is not None:
                limit = min(limit, duration_us)
            new_end = min(w.start + min_word_us, limit)
            if new_end > w.end:
                w.end = new_end
                _flag(w, FLAG_EXTENDED)
                report.extended += 1
            if w.end - w.start < min_word_us:
                _flag(w, FLAG_SHORT_WORD)
                report.short_unfixable += 1

    # 3. rebuild: ids in order, segment bounds always contain their words.
    result: list[Segment] = []
    for index, seg in enumerate(ordered):
        mine = [w for w in flat if w.seg == index]
        words = tuple(Word(w.start, w.end, w.text, w.prob, tuple(w.flags)) for w in mine)
        start, end = max(0, seg.start_us), max(seg.start_us, seg.end_us, 0)
        if duration_us is not None:
            start, end = min(start, duration_us), min(end, duration_us)
        if words:
            new_start, new_end = min(start, words[0].start_us), max(end, max(w.end_us for w in words))
            if (new_start, new_end) != (start, end):
                report.segments_expanded += 1
            start, end = new_start, new_end
        result.append(replace(seg, id=len(result), start_us=start, end_us=max(start, end), text=seg.text.strip(),
                              words=words))
    report.words_out = len(flat)
    return tuple(result), report


# -- hallucination guard ---------------------------------------------------------------------------


def _normalise(text: str) -> str:
    return " " + re.sub(r"[\W_]+", " ", text.casefold()).strip() + " "


def flag_hallucinations(segments: tuple[Segment, ...] | list[Segment], guard: Hallucination, *,
                        audio_end_us: int) -> tuple[Segment, ...]:
    """Add flags; never remove or edit text. Phrase: a known credit/filler phrase. Tail: a very short segment
    at the end of the audio whose words have a low mean probability (no_speech_prob / VAD alone are not enough)."""
    phrases = [_normalise(p) for p in guard.phrases if p.strip()]
    window_us = int(guard.tail_window_s * 1_000_000)
    max_len_us = int(guard.tail_max_duration_s * 1_000_000)
    out: list[Segment] = []
    for seg in segments:
        reasons: list[str] = []
        text = _normalise(seg.text)
        if any(p in text for p in phrases):
            reasons.append(FLAG_PHRASE)
        probs = [w.probability for w in seg.words if w.probability is not None]
        if (probs and seg.end_us >= audio_end_us - window_us and seg.end_us - seg.start_us <= max_len_us
                and sum(probs) / len(probs) < guard.tail_max_word_probability):
            reasons.append(FLAG_TAIL)
        if reasons:
            flags = tuple(dict.fromkeys([*seg.flags, FLAG_HALLUCINATION, *reasons]))
            seg = replace(seg, flags=flags)
        out.append(seg)
    return tuple(out)


def cue_eligible(segment: Segment) -> bool:
    """A flagged segment is never used as a candidate opening or closing cue."""
    return FLAG_HALLUCINATION not in segment.flags
