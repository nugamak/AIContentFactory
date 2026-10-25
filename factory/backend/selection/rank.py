"""s1.rank: choose the clips for a requested K from a pool document, a pure function of (pool, K) (S1.3; DECISIONS
S1.3-POOL-K, S1.3-CANDIDATE-COUNT, S1.3-RANK-PROVENANCE).

The pool never depends on K. Ranking is ONE greedy sequence of at most ``MAX_REQUESTED_CANDIDATES`` picks that is computed
from the pool alone; K only cuts it. Hence ``rank_pool(pool, 1) == rank_pool(pool, 5)[:1]``, and likewise for every K in
1..5 (the prefix property). The sequence takes, step by step, the candidate with the best adjusted score; a candidate that
overlaps a pick by more than ``rank_params.overlap_permille`` of the shorter span is skipped, and one that starts or ends
within ``rank_params.proximity_ms`` of a pick loses ``rank_params.proximity_penalty`` points (spread the clips over the
source). Ties break by start, end and id. If the pool holds fewer candidates than K, all of them are returned; K outside
1..5 is an invalid configuration (``InvalidK``), never a zero-clip success.

The adjusted score orders the picks; like the score it is NOT a probability that a clip performs well.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from factory.backend.selection.config import MAX_REQUESTED_CANDIDATES
from factory.backend.selection.pool import shared_permille, validate_pool

__all__ = ["InvalidK", "Pick", "rank_pool"]


class InvalidK(ValueError):
    """The requested number of clips is not an integer in 1..MAX_REQUESTED_CANDIDATES."""

    def __init__(self, k: object) -> None:
        self.k = k
        super().__init__(f"the requested number of clips must be an integer in 1..{MAX_REQUESTED_CANDIDATES}, got {k!r}")


@dataclass(frozen=True)
class Pick:
    rank: int                    # 1 = the best clip
    candidate_id: str
    start_us: int
    end_us: int
    score: int                   # the candidate's own score
    adjusted_score: int          # the score after the proximity penalty, which decided this pick


def _gap_us(a_start: int, a_end: int, b_start: int, b_end: int) -> int:
    """The silence between two spans (0 when they touch or overlap)."""
    return max(0, max(a_start, b_start) - min(a_end, b_end))


def _sequence(pool: Mapping[str, Any]) -> list[Pick]:
    params = pool["rank_params"]
    overlap_limit = params["overlap_permille"]
    near_us = params["proximity_ms"] * 1000
    penalty = params["proximity_penalty"]
    remaining: list[Mapping[str, Any]] = list(pool["candidates"])
    picks: list[Pick] = []
    while remaining and len(picks) < MAX_REQUESTED_CANDIDATES:
        best: tuple[tuple[int, int, int, str], int, int] | None = None
        for index, cand in enumerate(remaining):
            start, end = cand["start_us"], cand["end_us"]
            if any(shared_permille(start, end, p.start_us, p.end_us) > overlap_limit for p in picks):
                continue
            close = any(_gap_us(start, end, p.start_us, p.end_us) < near_us for p in picks)
            adjusted = cand["score"] - (penalty if close else 0)
            key = (-adjusted, start, end, cand["id"])
            if best is None or key < best[0]:
                best = (key, index, adjusted)
        if best is None:
            break
        chosen = remaining.pop(best[1])
        picks.append(Pick(len(picks) + 1, chosen["id"], chosen["start_us"], chosen["end_us"], chosen["score"], best[2]))
    return picks


def rank_pool(pool: Mapping[str, Any], k: int) -> tuple[Pick, ...]:
    """The best ``k`` clips of ``pool`` (fewer when the pool holds fewer); the pool is validated first."""
    if type(k) is not int or not 1 <= k <= MAX_REQUESTED_CANDIDATES:
        raise InvalidK(k)
    validate_pool(pool)
    return tuple(_sequence(pool)[:k])
