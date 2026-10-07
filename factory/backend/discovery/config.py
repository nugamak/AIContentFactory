"""Versioned repository config for Discovery: configs/youtube.toml and configs/discovery_ranking.toml."""

from __future__ import annotations

import tomllib
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Api(Strict):
    base_url: str = Field(pattern=r"^https://[A-Za-z0-9.-]+(/[A-Za-z0-9._~/-]*)?$")
    quota_time_zone: str
    facts_version: str = Field(min_length=1, max_length=60)
    facts_checked: str
    env_var: str = Field(pattern=r"^[A-Z][A-Z0-9_]{0,63}$")


class Bucket(Strict):
    unit: Literal["calls", "units"]
    google_default_per_day: int = Field(ge=0)
    factory_allowance_per_day: int = Field(ge=0)

    @model_validator(mode="after")
    def _never_above_google(self) -> Bucket:
        if self.factory_allowance_per_day > self.google_default_per_day:
            raise ValueError("the Factory allowance cannot exceed the quota Google grants by default")
        return self


class Operation(Strict):
    bucket: str
    units: int = Field(ge=0)


class Limits(Strict):
    max_queries: int = Field(ge=1, le=20)
    max_pages_per_query: int = Field(ge=1, le=5)
    max_results_per_page: int = Field(ge=1, le=50)
    max_candidates_per_run: int = Field(ge=1, le=500)
    max_baseline_channels: int = Field(ge=0, le=50)
    baseline_uploads: int = Field(ge=0, le=50)


class Retention(Strict):
    days: int = Field(ge=1, le=30)          # Route A: never more than 30 days
    purge_margin_hours: int = Field(ge=0, le=72)


class YouTubeConfig(Strict):
    api: Api
    buckets: dict[str, Bucket]
    operations: dict[str, Operation]
    limits: Limits
    retention: Retention

    @model_validator(mode="after")
    def _operations_use_known_buckets(self) -> YouTubeConfig:
        for name, op in self.operations.items():
            if op.bucket not in self.buckets:
                raise ValueError(f"operation {name} uses an unknown bucket {op.bucket!r}")
        return self


class Ratio(Strict):
    high: float = Field(gt=1.0)
    medium: float = Field(gt=0.0)


class OutlierCfg(Ratio):
    min_baseline_videos: int = Field(ge=1)
    baseline_min_age_hours: float = Field(ge=0)
    source_min_age_hours: float = Field(ge=0)


class VelocityCfg(Ratio):
    min_age_hours: float = Field(gt=0)
    min_snapshot_gap_hours: float = Field(gt=0)
    age_match_factor: float = Field(gt=1, le=4)     # baseline uploads aged age/f .. age*f only
    min_matched_videos: int = Field(ge=1, le=50)


class Band(Strict):
    high: int = Field(ge=0, le=100)
    medium: int = Field(ge=0, le=100)


class AiCfg(Strict):
    role: str
    prompt: str
    batch_size: int = Field(ge=1, le=25)
    max_output_tokens: int = Field(ge=100, le=8000)


class RankingConfig(Strict):
    version: str = Field(min_length=1, max_length=30)
    channel_outlier: OutlierCfg
    velocity: VelocityCfg
    niche_relevance: Band
    short_potential: Band
    ai: AiCfg
    weights: dict[Literal["CHANNEL_OUTLIER", "VELOCITY", "NICHE_RELEVANCE", "SHORT_POTENTIAL"], float]

    @model_validator(mode="after")
    def _weights(self) -> RankingConfig:
        if set(self.weights) != {"CHANNEL_OUTLIER", "VELOCITY", "NICHE_RELEVANCE", "SHORT_POTENTIAL"}:
            raise ValueError("weights must name all four components")
        if any(w < 0 for w in self.weights.values()) or sum(self.weights.values()) <= 0:
            raise ValueError("weights must be >= 0 and not all zero")
        return self


@lru_cache(maxsize=8)
def _load(path: Path, mtime: float) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _read(path: Path) -> dict:
    return _load(path, path.stat().st_mtime)


def youtube_config(configs_dir: Path) -> YouTubeConfig:
    return YouTubeConfig.model_validate(_read(configs_dir / "youtube.toml"))


def ranking_config(configs_dir: Path) -> RankingConfig:
    return RankingConfig.model_validate(_read(configs_dir / "discovery_ranking.toml"))
