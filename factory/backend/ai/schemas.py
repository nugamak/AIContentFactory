"""Validated shapes for model output. Raw AI output is never trusted (report section Z).

Everything a model returns is parsed into these strict models before any
pipeline step may use it: unknown keys, missing keys, out-of-range scores and
oversized text are rejected. Model output is data, never instructions.
"""

from __future__ import annotations

import json
from enum import StrEnum
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from factory.backend.ai.roles import AIRole

Score = Annotated[int, Field(ge=0, le=100)]
Reason = Annotated[str, Field(min_length=1, max_length=300)]
MAX_RAW_CHARS = 20_000


class ModelOutputError(ValueError):
    """The model's answer could not be accepted. The caller retries or discards it."""


class CandidateScore(BaseModel):
    """One model's opinion about one source candidate."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=False)

    provider: str = Field(min_length=1, max_length=40)
    model: str = Field(min_length=1, max_length=140)
    role: AIRole
    hook_score: Score
    standalone_score: Score
    visual_score: Score
    payoff_score: Score
    short_potential_score: Score
    confidence: float = Field(ge=0.0, le=1.0)
    reasons: list[Reason] = Field(default_factory=list, max_length=8)


class SafetyVerdict(StrEnum):
    SAFE = "SAFE"
    REVIEW = "REVIEW"
    BLOCK = "BLOCK"


class SafetyResult(BaseModel):
    """CONTENT_SAFETY output. An auxiliary signal only: it can hold a clip back
    for review, but it never makes a clip publishable. Rights rules (UNKNOWN
    never auto-publishes, AN-5) are checked separately and always win."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: str = Field(min_length=1, max_length=40)
    model: str = Field(min_length=1, max_length=140)
    verdict: SafetyVerdict
    categories: list[Annotated[str, Field(min_length=1, max_length=60)]] = Field(default_factory=list, max_length=12)
    confidence: float = Field(ge=0.0, le=1.0)


def _load(raw: str | dict[str, Any]) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if len(raw) > MAX_RAW_CHARS:
        raise ModelOutputError("model output is too long")
    text = raw.strip()
    if text.startswith("```"):                      # tolerate a fenced JSON block, nothing else
        text = text.strip("`")
        text = text[4:] if text.lower().startswith("json") else text
    try:
        data = json.loads(text)
    except (ValueError, RecursionError) as exc:      # RecursionError: hostile nesting depth
        raise ModelOutputError("model output is not valid JSON") from exc
    if not isinstance(data, dict):
        raise ModelOutputError("model output must be a JSON object")
    return data


def parse_candidate_score(raw: str | dict[str, Any], *, provider: str, model: str, role: AIRole) -> CandidateScore:
    """Validate a model answer. provider / model / role come from the router, not the model."""
    data = _load(raw)
    data = {**data, "provider": provider, "model": model, "role": role.value}
    try:
        return CandidateScore.model_validate(data)
    except ValidationError as exc:
        raise ModelOutputError(f"model output failed validation: {exc.error_count()} problem(s)") from exc


def parse_safety_result(raw: str | dict[str, Any], *, provider: str, model: str) -> SafetyResult:
    data = {**_load(raw), "provider": provider, "model": model}
    try:
        return SafetyResult.model_validate(data)
    except ValidationError as exc:
        raise ModelOutputError(f"safety output failed validation: {exc.error_count()} problem(s)") from exc


# -- Phase 5: Discovery metadata ranking (prompt discovery.rank_metadata v1) ---------

RANK_SCHEMA_ID = "discovery.rank_metadata.v1"
CandidateRef = Annotated[str, Field(pattern=r"^c[0-9]{1,3}$")]
ShortReason = Annotated[str, Field(min_length=1, max_length=160)]


class RankItem(BaseModel):
    """One candidate's metadata-only judgement. The ref is the Factory's own opaque label, never an ID."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    ref: CandidateRef
    niche_relevance: Score
    short_potential: Score
    reasons: list[ShortReason] = Field(default_factory=list, max_length=3)

    @field_validator("reasons")
    @classmethod
    def _plain_text(cls, value: list[str]) -> list[str]:
        # Model output that read untrusted input is untrusted: no links, no markup (spec §48).
        for reason in value:
            lowered = reason.lower()
            if "://" in lowered or "www." in lowered or "<" in reason or ">" in reason:
                raise ValueError("reasons must be plain text without links or markup")
        return value


class RankMetadataResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    items: list[RankItem] = Field(min_length=1, max_length=50)


RANK_METADATA_SCHEMA: dict[str, Any] = RankMetadataResult.model_json_schema()


def parse_rank_metadata(raw: str | dict[str, Any], expected_refs: list[str]) -> RankMetadataResult:
    """Validate against the Factory-owned schema, then require every ref exactly once."""
    try:
        result = RankMetadataResult.model_validate(_load(raw))
    except ValidationError as exc:
        raise ModelOutputError(f"ranking output failed validation: {exc.error_count()} problem(s)") from exc
    refs = [item.ref for item in result.items]
    if len(refs) != len(set(refs)) or set(refs) != set(expected_refs):
        raise ModelOutputError("ranking output must cover every candidate exactly once")
    return result
