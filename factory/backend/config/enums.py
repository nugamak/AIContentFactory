"""Enumerations shared by configuration, database and engine code."""

from __future__ import annotations

from enum import StrEnum


class DiscoveryMode(StrEnum):
    AUTO_DISCOVERY = "AUTO_DISCOVERY"
    SPECIFIC_TOPIC = "SPECIFIC_TOPIC"
    TREND_WATCH = "TREND_WATCH"
    MANUAL_SEARCH = "MANUAL_SEARCH"


class ApprovalMode(StrEnum):
    AUTO = "AUTO"
    REVIEW = "REVIEW"
    MANUAL = "MANUAL"


class Platform(StrEnum):
    YOUTUBE = "YOUTUBE"
    TIKTOK = "TIKTOK"
    INSTAGRAM = "INSTAGRAM"


class SourceType(StrEnum):
    STANDARD_VIDEO = "STANDARD_VIDEO"
    LONG_FORM_VIDEO = "LONG_FORM_VIDEO"
    STREAM_VOD = "STREAM_VOD"
    LIVE_STREAM = "LIVE_STREAM"
    SHORT = "SHORT"
    PODCAST = "PODCAST"
    LOCAL_FILE = "LOCAL_FILE"
    CLOUD_MEDIA = "CLOUD_MEDIA"


class RightsStatus(StrEnum):
    OWN = "OWN"
    LICENSED = "LICENSED"
    PUBLIC_DOMAIN = "PUBLIC_DOMAIN"
    CREATIVE_COMMONS = "CREATIVE_COMMONS"
    PARTNER = "PARTNER"
    UNKNOWN = "UNKNOWN"


class OverrideScope(StrEnum):
    THIS_RUN_ONLY = "THIS_RUN_ONLY"
    HOURS_24 = "HOURS_24"
    DAYS_7 = "DAYS_7"
    UNTIL_DISABLED = "UNTIL_DISABLED"


class CatchUpPolicy(StrEnum):
    SKIP = "SKIP"
    QUEUE_ONE = "QUEUE_ONE"
    QUEUE_ALL = "QUEUE_ALL"


class QueryIntent(StrEnum):
    TREND = "TREND"
    NEWS = "NEWS"
    GAMEPLAY = "GAMEPLAY"
    REACTION = "REACTION"
    GUIDE = "GUIDE"
    FUNNY = "FUNNY"
    DISCOVERY = "DISCOVERY"
    STREAM = "STREAM"
    REVIEW = "REVIEW"
    TUTORIAL = "TUTORIAL"


class EntityStatus(StrEnum):
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
    ARCHIVED = "ARCHIVED"


class ConfigLevel(StrEnum):
    GLOBAL = "GLOBAL"
    ACCOUNT = "ACCOUNT"
    CATEGORY = "CATEGORY"
    CAMPAIGN = "CAMPAIGN"
    OVERRIDE = "OVERRIDE"
