"""SourceProvider: search and metadata for one external platform (spec §18A, §29).

Only as broad as Phase 5 needs: search, video metadata, channel metadata and
a channel's recent uploads (for the channel baseline). A SourceProvider never
downloads media; MediaDownloader (§30) is a separate, later abstraction.

Everything a provider returns is third-party data: untrusted text, kept only
as long as the retention rules allow (§29A).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from factory.backend.discovery.quota import QuotaGuard

Duration = Literal["any", "short", "medium", "long"]
Order = Literal["relevance", "date", "viewCount"]


@dataclass(frozen=True)
class SearchQuery:
    text: str
    max_results: int
    order: Order = "relevance"
    language: str | None = None          # relevance language (ISO 639-1)
    region: str | None = None            # ISO 3166-1 alpha-2
    published_after: datetime | None = None
    duration: Duration = "any"


@dataclass(frozen=True)
class SearchHit:
    external_id: str
    position: int                         # 0-based rank within the page


@dataclass(frozen=True)
class SearchPage:
    hits: tuple[SearchHit, ...]
    next_page_token: str | None


@dataclass(frozen=True)
class VideoMetadata:
    external_id: str
    title: str | None
    description: str | None
    channel_id: str | None
    channel_title: str | None
    published_at: datetime | None
    duration_us: int | None              # SOURCE time domain, integer microseconds
    views: int | None                    # None = not reported (hidden or absent), never 0
    likes: int | None
    comments: int | None
    tags: tuple[str, ...] = ()
    category_id: str | None = None
    default_language: str | None = None
    default_audio_language: str | None = None
    live_broadcast_content: str | None = None    # none | live | upcoming
    thumbnail_url: str | None = None
    license: str | None = None           # provider-reported licence: evidence only, never a rights status
    embeddable: bool | None = None
    made_for_kids: bool | None = None
    definition: str | None = None        # hd | sd
    caption: bool | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ChannelInfo:
    channel_id: str
    title: str | None
    subscribers: int | None              # None when the channel hides it
    views: int | None
    videos: int | None
    uploads_playlist_id: str | None


@dataclass(frozen=True)
class VideoStats:
    """A baseline video: just what the channel baseline needs."""

    external_id: str
    published_at: datetime | None
    views: int | None


class ProviderError(Exception):
    """A provider request failed. ``message`` is Factory wording, never the provider's raw text."""

    def __init__(self, code: str, message: str, *, transient: bool = False, http_status: int | None = None,
                 reason: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.transient = transient
        self.http_status = http_status
        self.reason = reason


class SourceProvider(ABC):
    provider: str

    @abstractmethod
    def search(self, query: SearchQuery, page_token: str | None, quota: QuotaGuard) -> SearchPage: ...

    @abstractmethod
    def videos(self, ids: list[str], quota: QuotaGuard) -> dict[str, VideoMetadata]:
        """Metadata for up to many IDs. An ID that is missing from the answer is not retrievable now."""

    @abstractmethod
    def channels(self, ids: list[str], quota: QuotaGuard) -> dict[str, ChannelInfo]: ...

    @abstractmethod
    def recent_uploads(self, channel: ChannelInfo, limit: int, quota: QuotaGuard) -> list[VideoStats]: ...

    @abstractmethod
    def canonical_url(self, external_id: str) -> str: ...

    @abstractmethod
    def normalize_id(self, value: str) -> str | None:
        """The provider's external ID from an ID or a known URL form, or None. Dedup key (spec §26)."""
