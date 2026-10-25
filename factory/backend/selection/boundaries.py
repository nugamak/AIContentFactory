"""The boundary lattice: the word boundaries where a clip may start or end (S1.3; DECISIONS S1.3-PUNCT, S1.3-LANG).

A boundary ``b`` is the gap between word ``b - 1`` and word ``b`` (0 is the media start, ``n`` the media end). The lattice
uses the silences in the word timing; the ASR runs on silence-stripped audio, so VAD-removed silences appear as word gaps.
Boundaries come in three levels, each a superset of the one before:

1. the media edges and every gap of at least ``min_pause_ms``;
2. adds the gaps of at least ``soft_pause_ms`` and, for every topic peak, the largest gap within ``topic_snap_ms`` of it
   (the cut snaps to a pause: a topic peak itself is coarse);
3. adds a grid of one boundary per cohesion block, so continuous speech without any pause still has candidates.

At most ``max_boundaries_per_min`` boundaries per started minute are kept per level, the strongest pauses first. A clip
is padded by half of the silence next to it (capped by ``max_lead_ms`` / ``max_tail_ms``), so it never clips a neighbouring
word.
"""

from __future__ import annotations

import bisect

from factory.backend.selection.cohesion import TopicMap
from factory.backend.selection.config import SelectionConfig
from factory.backend.selection.transcript_view import TranscriptView

KIND_EDGE = "MEDIA_EDGE"
KIND_PAUSE = "PAUSE"
KIND_SOFT = "SOFT_PAUSE"
KIND_GRID = "GRID"
KINDS = (KIND_EDGE, KIND_PAUSE, KIND_SOFT, KIND_GRID)
LEVELS = (1, 2, 3)


def boundary_kind(view: TranscriptView, cfg: SelectionConfig, b: int) -> str:
    if b <= 0 or b >= len(view.words):
        return KIND_EDGE
    gap = view.gaps[b]
    if gap >= cfg.lattice.min_pause_ms * 1000:
        return KIND_PAUSE
    if gap >= cfg.lattice.soft_pause_ms * 1000:
        return KIND_SOFT
    return KIND_GRID


def start_us(view: TranscriptView, cfg: SelectionConfig, b: int) -> int:
    """Where a window that starts at word ``b`` begins: its first word minus half of the silence before it (capped)."""
    lead = min(cfg.lattice.max_lead_ms * 1000, view.gaps[b] // 2)
    return max(0, view.words[b].start_us - lead)


def end_us(view: TranscriptView, cfg: SelectionConfig, b: int) -> int:
    """Where a window that ends before word ``b`` ends: its last word plus half of the silence after it (capped)."""
    tail = min(cfg.lattice.max_tail_ms * 1000, view.gaps[b] // 2)
    return min(view.duration_us, view.words[b - 1].end_us + tail)


def _topic_gaps(view: TranscriptView, cfg: SelectionConfig, topic: TopicMap) -> set[int]:
    """For each topic peak the boundary with the largest silence within ``topic_snap_ms`` of it (nearest, then earliest)."""
    n = len(view.words)
    starts = [w.start_us for w in view.words]
    snap = cfg.cohesion.topic_snap_ms * 1000
    found: set[int] = set()
    for time_us, _depth in topic.peaks:
        low = max(1, bisect.bisect_left(starts, time_us - snap))
        high = min(n, bisect.bisect_right(starts, time_us + snap))
        if low < high:
            found.add(min(range(low, high), key=lambda g: (-view.gaps[g], abs(starts[g] - time_us), g)))
    return found


def lattice(view: TranscriptView, cfg: SelectionConfig, topic: TopicMap, level: int) -> tuple[int, ...]:
    """The sorted boundaries of one level, media edges included; empty for a transcript without words."""
    if level not in LEVELS:
        raise ValueError(f"unknown lattice level {level!r}")
    n = len(view.words)
    if n == 0:
        return ()
    min_gap, soft_gap = cfg.lattice.min_pause_ms * 1000, cfg.lattice.soft_pause_ms * 1000
    picked = {g for g in range(1, n) if view.gaps[g] >= (soft_gap if level >= 2 else min_gap)}
    if level >= 2:
        picked |= _topic_gaps(view, cfg, topic)
    if level >= 3:
        picked |= set(range(cfg.cohesion.block_words, n, cfg.cohesion.block_words))
    limit = cfg.lattice.max_boundaries_per_min * max(1, (view.duration_us + 59_999_999) // 60_000_000)
    if len(picked) > limit:
        picked = set(sorted(picked, key=lambda g: (-view.gaps[g], g))[:limit])
    return tuple(sorted(picked | {0, n}))
