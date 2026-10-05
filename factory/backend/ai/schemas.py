"""Validated shapes for model output. Raw AI output is never trusted (report section Z).

Everything a model returns is parsed into these strict models before any
pipeline step may use it: unknown keys, missing keys, out-of-range scores and
oversized text are rejected. Model output is data, never instructions.
"""

from __future__ import annotations

import json
from enum import StrEnum
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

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
    except ValueError as exc:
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
