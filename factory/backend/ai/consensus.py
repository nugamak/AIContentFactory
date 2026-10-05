"""Consensus policy for ranking candidates (foundation only; runs from Phase 5).

    100 candidates -> BULK_FILTER -> ~30 -> SECOND_FILTER -> ~15
      -> PRIMARY_ANALYSIS -> ~5 -> FINAL_REVIEW -> best candidates

TIE_BREAKER is exceptional: it is called only when two opinions on the same
candidate disagree by more than the threshold, never on every candidate.
Vision (VISION_ANALYSIS) looks at representative keyframes extracted with
FFmpeg, not at whole videos, unless a model explicitly supports video input.
"""

from __future__ import annotations

from dataclasses import dataclass

from factory.backend.ai.roles import AIRole
from factory.backend.ai.schemas import CandidateScore


@dataclass(frozen=True)
class FunnelStage:
    role: AIRole
    keep: int


@dataclass(frozen=True)
class ConsensusPolicy:
    stages: tuple[FunnelStage, ...] = (
        FunnelStage(AIRole.BULK_FILTER, 30),
        FunnelStage(AIRole.SECOND_FILTER, 15),
        FunnelStage(AIRole.PRIMARY_ANALYSIS, 5),
        FunnelStage(AIRole.FINAL_REVIEW, 3),
    )
    disagreement_threshold: int = 30      # points of short_potential_score
    keyframes_per_candidate: int = 6      # VISION_ANALYSIS input, not full video

    def plan(self, candidates: int) -> list[tuple[AIRole, int, int]]:
        """(role, candidates in, candidates kept) for each stage."""
        out: list[tuple[AIRole, int, int]] = []
        remaining = max(0, candidates)
        for stage in self.stages:
            kept = min(remaining, stage.keep)
            out.append((stage.role, remaining, kept))
            remaining = kept
        return out

    def needs_tie_breaker(self, a: CandidateScore, b: CandidateScore) -> bool:
        return abs(a.short_potential_score - b.short_potential_score) > self.disagreement_threshold
