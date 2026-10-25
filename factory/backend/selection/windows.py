"""Candidate windows: every pair of lattice boundaries that makes a clip, and the hard exclusions (S1.3; DECISIONS
S1.3-EXCLUSIONS, S1.3-DURATION).

A window is the words ``[first, end)`` between two boundaries, padded as ``boundaries.start_us`` / ``end_us`` say. Only
structural problems remove a candidate; everything about quality is a score, not an exclusion. Each rejected pair is counted
under the FIRST code that applies, in this order:

* ``TOO_FEW_WORDS`` — fewer than ``exclusion.min_words`` words;
* ``INVALID_TIMING`` — a word of the window starts before the previous word ends (or the padded window is empty);
* ``DURATION_OUT_OF_BOUNDS`` — the padded duration is outside ``[duration.min_ms, duration.max_ms]``;
* ``BOUNDARY_HALLUCINATED`` — the first or the last word sits in a hallucination-flagged segment (``cue_eligible``);
* ``UNCOVERED_SPEECH`` — the window overlaps an UNCOVERED_VAD_SPAN longer than ``exclusion.uncovered_tolerance_ms``;
* ``ASR_BELOW_FLOOR`` — the mean word probability is below ``exclusion.asr_floor_permille``. The floor is 0 (disabled) by
  default: low ASR confidence is a scored penalty, never an exclusion, until the Golden Set justifies a floor.

Pairs whose first words are further apart than ``duration.max_ms`` can only be too long and are not visited.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from factory.backend.selection.boundaries import boundary_kind, end_us, start_us
from factory.backend.selection.config import SelectionConfig
from factory.backend.selection.transcript_view import TranscriptView

TOO_FEW_WORDS = "TOO_FEW_WORDS"
INVALID_TIMING = "INVALID_TIMING"
DURATION_OUT_OF_BOUNDS = "DURATION_OUT_OF_BOUNDS"
BOUNDARY_HALLUCINATED = "BOUNDARY_HALLUCINATED"
UNCOVERED_SPEECH = "UNCOVERED_SPEECH"
ASR_BELOW_FLOOR = "ASR_BELOW_FLOOR"
EXCLUSION_CODES = (DURATION_OUT_OF_BOUNDS, BOUNDARY_HALLUCINATED, UNCOVERED_SPEECH, INVALID_TIMING, TOO_FEW_WORDS,
                   ASR_BELOW_FLOOR)


@dataclass(frozen=True)
class Window:
    first: int           # first word index
    end: int             # exclusive end word index
    start_us: int        # padded
    end_us: int          # padded
    kind_start: str
    kind_end: str


def enumerate_windows(view: TranscriptView, cfg: SelectionConfig, bounds: Sequence[int]
                      ) -> tuple[list[Window], dict[str, int]]:
    """The valid windows between the boundaries ``bounds`` (ascending, the last one the media end) and the exclusion counts."""
    excluded = {code: 0 for code in EXCLUSION_CODES}
    words = view.words
    n = len(words)
    min_us, max_us = cfg.duration.min_ms * 1000, cfg.duration.max_ms * 1000
    tolerance = cfg.exclusion.uncovered_tolerance_ms * 1000
    floor_ppm = cfg.exclusion.asr_floor_permille * 1000
    uncovered = [(a, b) for a, b in view.uncovered_us if b - a > tolerance]
    out: list[Window] = []
    for i, first in enumerate(bounds):
        if first >= n:
            break
        begin = start_us(view, cfg, first)
        for j in range(i + 1, len(bounds)):
            end = bounds[j]
            if words[end - 1].start_us - words[first].start_us > max_us:
                break
            if end - first < cfg.exclusion.min_words:
                excluded[TOO_FEW_WORDS] += 1
                continue
            finish = end_us(view, cfg, end)
            if view.bad_prefix[end] - view.bad_prefix[first + 1] > 0 or finish <= begin:
                excluded[INVALID_TIMING] += 1
                continue
            if not min_us <= finish - begin <= max_us:
                excluded[DURATION_OUT_OF_BOUNDS] += 1
                continue
            if view.halluc[words[first].seg] or view.halluc[words[end - 1].seg]:
                excluded[BOUNDARY_HALLUCINATED] += 1
                continue
            if any(a < finish and begin < b for a, b in uncovered):
                excluded[UNCOVERED_SPEECH] += 1
                continue
            if floor_ppm and view.prob_prefix[end] - view.prob_prefix[first] < floor_ppm * (end - first):
                excluded[ASR_BELOW_FLOOR] += 1
                continue
            out.append(Window(first, end, begin, finish, boundary_kind(view, cfg, first), boundary_kind(view, cfg, end)))
    return out, excluded
