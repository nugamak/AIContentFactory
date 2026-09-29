"""Configuration models.

A *layer* is a partial dict written at one level (global, account, category,
campaign, one-time override). The resolver merges layers top-down and
validates the result into :class:`EffectiveConfig`, which is complete,
strict (unknown keys are errors) and immutable.
"""

from __future__ import annotations

from datetime import time
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from factory.backend.config.enums import (
    ApprovalMode,
    CatchUpPolicy,
    DiscoveryMode,
    Platform,
    QueryIntent,
    RightsStatus,
    SourceType,
)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, use_enum_values=False)


class AccountSection(Strict):
    name: str = Field(min_length=1, max_length=80)
    broad_niche: str = Field(min_length=1, max_length=120)
    language: str = "en"
    timezone: str = "Asia/Tashkent"
    platforms: tuple[Platform, ...] = (Platform.YOUTUBE, Platform.TIKTOK, Platform.INSTAGRAM)
    daily_target: int = Field(default=3, ge=0, le=100)
    approval_mode: ApprovalMode = ApprovalMode.REVIEW

    @field_validator("timezone")
    @classmethod
    def _iana_timezone(cls, value: str) -> str:
        # Spec §97: IANA names only, never invented.
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"unknown IANA time zone: {value!r}") from exc
        return value


class DiscoverySection(Strict):
    mode: DiscoveryMode = DiscoveryMode.AUTO_DISCOVERY
    optional_topic: str | None = None
    keywords: tuple[str, ...] = ()
    negative_keywords: tuple[str, ...] = ()
    languages: tuple[str, ...] = ("en",)
    freshness_days: int = Field(default=7, ge=1, le=365)
    source_types: tuple[SourceType, ...] = (
        SourceType.STANDARD_VIDEO,
        SourceType.LONG_FORM_VIDEO,
        SourceType.STREAM_VOD,
    )
    query_intents: tuple[QueryIntent, ...] = ()
    min_views: int = Field(default=0, ge=0)
    min_engagement_rate: float = Field(default=0.0, ge=0.0, le=1.0)
    preferred_channels: tuple[str, ...] = ()
    excluded_channels: tuple[str, ...] = ()
    candidate_limit: int = Field(default=30, ge=1, le=500)
    ranking_profile: str = "default"
    moment_profile: str = "default"
    schedule: str | None = None  # cron-like, evaluated in the account time zone

    @model_validator(mode="after")
    def _topic_rules(self) -> DiscoverySection:
        # Spec §10: AUTO_DISCOVERY never needs a topic. SPECIFIC_TOPIC does.
        if self.mode is DiscoveryMode.SPECIFIC_TOPIC and not (self.optional_topic or "").strip():
            raise ValueError("discovery.mode SPECIFIC_TOPIC requires discovery.optional_topic")
        return self


class PublishingSection(Strict):
    slots: tuple[time, ...] = (time(10, 0), time(15, 0), time(20, 0))
    catch_up_policy: CatchUpPolicy = CatchUpPolicy.QUEUE_ONE
    max_catch_up_per_day: int = Field(default=1, ge=0, le=20)


class RightsSection(Strict):
    """Which rights statuses may be published without a human approving each clip."""

    auto_publish_statuses: tuple[RightsStatus, ...] = (
        RightsStatus.OWN,
        RightsStatus.LICENSED,
        RightsStatus.PUBLIC_DOMAIN,
        RightsStatus.CREATIVE_COMMONS,
        RightsStatus.PARTNER,
    )
    allow_download_unknown: bool = True  # AN-5: download for analysis is allowed

    @field_validator("auto_publish_statuses")
    @classmethod
    def _never_auto_publish_unknown(cls, value: tuple[RightsStatus, ...]) -> tuple[RightsStatus, ...]:
        # Spec §32 and decision AN-5: UNKNOWN rights always require manual approval.
        if RightsStatus.UNKNOWN in value:
            raise ValueError("UNKNOWN rights can never be auto-published; approve such clips manually in REVIEW")
        return value


class BrandingSection(Strict):
    enabled: bool = True
    watermark_asset: str | None = None
    watermark_position: str = Field(default="top_right", pattern="^(top|bottom)_(left|right)$")
    watermark_opacity: float = Field(default=0.8, ge=0.0, le=1.0)
    font: str = "Inter"
    intro_asset: str | None = None
    outro_asset: str | None = None


class SubtitlesSection(Strict):
    enabled: bool = True
    style: str = "default"
    karaoke: bool = True
    max_words_per_line: int = Field(default=4, ge=1, le=12)


class AIRoles(Strict):
    """Maps a task role to 'provider:model'. 'mock' needs no key and costs nothing."""

    cheap_filter: str = "mock"
    analyst: str = "mock"
    writer: str = "mock"
    vision: str = "mock"


class BudgetSection(Strict):
    """Spending limits in USD. 0 means paid calls are disabled (AN-7: not set yet)."""

    per_job_usd: float = Field(default=0.0, ge=0.0)
    daily_usd: float = Field(default=0.0, ge=0.0)
    monthly_usd: float = Field(default=0.0, ge=0.0)


class ExperimentsSection(Strict):
    enabled: bool = False


class ListsSection(Strict):
    channel_blacklist: tuple[str, ...] = ()
    channel_whitelist: tuple[str, ...] = ()
    keyword_blacklist: tuple[str, ...] = ()


class EffectiveConfig(Strict):
    account: AccountSection
    discovery: DiscoverySection = DiscoverySection()
    publishing: PublishingSection = PublishingSection()
    rights: RightsSection = RightsSection()
    branding: BrandingSection = BrandingSection()
    subtitles: SubtitlesSection = SubtitlesSection()
    ai: AIRoles = AIRoles()
    budgets: BudgetSection = BudgetSection()
    experiments: ExperimentsSection = ExperimentsSection()
    lists: ListsSection = ListsSection()


# Lists at these paths are combined across levels instead of replaced, so a
# campaign can add an excluded channel without dropping the account's own.
UNION_LIST_PATHS: frozenset[tuple[str, ...]] = frozenset(
    {
        ("discovery", "negative_keywords"),
        ("discovery", "excluded_channels"),
        ("lists", "channel_blacklist"),
        ("lists", "keyword_blacklist"),
    }
)


class LayerError(ValueError):
    pass


def validate_layer_keys(layer: dict[str, Any], model: type[BaseModel] = EffectiveConfig, path: str = "") -> None:
    """Reject keys that do not exist in the schema (catches typos in config files).

    Values are validated later, on the merged result.
    """
    if not isinstance(layer, dict):
        raise LayerError(f"{path or 'layer'} must be a table/object")
    for key, value in layer.items():
        field = model.model_fields.get(key)
        where = f"{path}.{key}" if path else key
        if field is None:
            raise LayerError(f"unknown config key: {where}")
        annotation = field.annotation
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            validate_layer_keys(value, annotation, where)
