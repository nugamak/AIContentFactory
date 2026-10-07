"""Source-level dedup, provider metadata, rights evidence and metric snapshots (spec §14A, §26, §29A, §32).

* One Source per (provider, external_id), factory-wide (FA-SOURCE). The ID is
  the provider's own video ID, normalised from any known URL form, so the
  same video found by two queries, two runs or two accounts is one row.
* The insert is ``ON CONFLICT DO NOTHING`` on the unique key followed by a
  read, so two runs that find the same video at the same moment still end up
  with one Source; each run gets its own DiscoveryEvent.
* Provider metadata is third-party data: it gets fetched_at / refresh_due_at
  and is purged when it is due (retention.py). The Source identity (provider,
  external ID, canonical URL, first seen) and the rights status are the
  Factory's own record and stay.
* Rights: the provider-reported licence is stored as evidence only. The
  status stays UNKNOWN; nothing in Phase 5 sets any other status (§32, §165).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Connection, delete, insert, select, update
from sqlalchemy.dialects import postgresql, sqlite

from factory.backend.core.ids import new_ulid
from factory.backend.database.models import DiscoveryEvent, Source, SourceMetricSnapshot, SourceScore
from factory.backend.discovery.provider import ChannelInfo, VideoMetadata

_sources = Source.__table__
_events = DiscoveryEvent.__table__
_snapshots = SourceMetricSnapshot.__table__
_scores = SourceScore.__table__

METADATA_COLUMNS = ("title", "channel_id", "channel_title", "published_at", "duration_us", "provider_metadata",
                    "rights_evidence")


def _insert_ignore(conn: Connection, values: dict[str, Any]) -> None:
    dialect = conn.dialect.name
    if dialect == "sqlite":
        stmt = sqlite.insert(_sources).values(**values).on_conflict_do_nothing(
            index_elements=["provider", "external_id"])
    elif dialect == "postgresql":
        stmt = postgresql.insert(_sources).values(**values).on_conflict_do_nothing(
            index_elements=["provider", "external_id"])
    else:                                                   # pragma: no cover - V1 runs on SQLite
        raise RuntimeError(f"no race-safe insert for {dialect}")
    conn.execute(stmt)


def ensure_source(conn: Connection, *, provider: str, external_id: str, canonical_url: str, now: datetime) -> Any:
    """The one Source row for this item; created on first sight. Returns (id, version, metadata_state, first_seen_at)."""
    _insert_ignore(conn, {
        "id": new_ulid(), "provider": provider, "external_id": external_id, "canonical_url": canonical_url,
        "first_seen_at": now, "metadata_state": "UNAVAILABLE", "rights_status": "UNKNOWN", "version": 1,
        "created_at": now, "updated_at": now,
    })
    return conn.execute(select(_sources.c.id, _sources.c.version, _sources.c.metadata_state,
                               _sources.c.first_seen_at).where(
        _sources.c.provider == provider, _sources.c.external_id == external_id)).one()


def provider_metadata(video: VideoMetadata) -> dict[str, Any]:
    return {
        "description": video.description, "tags": list(video.tags), "category_id": video.category_id,
        "default_language": video.default_language, "default_audio_language": video.default_audio_language,
        "live_broadcast_content": video.live_broadcast_content, "thumbnail_url": video.thumbnail_url,
        "embeddable": video.embeddable, "made_for_kids": video.made_for_kids, "definition": video.definition,
        "caption": video.caption,
    }


def rights_evidence(provider: str, video: VideoMetadata, url: str, now: datetime) -> dict[str, Any]:
    """What the provider reported about the licence. Evidence only: it never sets a rights status."""
    return {"kind": "PROVIDER_REPORTED_LICENCE", "provider": provider, "license": video.license,
            "source_url": url, "observed_at": now.isoformat(),
            "note": "Provider-reported licence; not a permission. Rights status stays UNKNOWN."}


def refresh_metadata(conn: Connection, row: Any, *, provider: str, video: VideoMetadata, url: str, now: datetime,
                     retention_days: int) -> None:
    conn.execute(update(_sources).where(_sources.c.id == row.id).values(
        metadata_state="AVAILABLE", fetched_at=now, refresh_due_at=now + timedelta(days=retention_days),
        title=video.title, channel_id=video.channel_id, channel_title=video.channel_title,
        published_at=video.published_at, duration_us=video.duration_us, provider_metadata=provider_metadata(video),
        rights_evidence=rights_evidence(provider, video, url, now), version=_sources.c.version + 1, updated_at=now))


def mark_unavailable(conn: Connection, row: Any, *, now: datetime) -> None:
    """The provider no longer returns it (deleted, private, blocked): drop its third-party metadata.

    Scores judged from that metadata (METADATA_ONLY) go with it, as in the retention purge.
    """
    conn.execute(update(_sources).where(_sources.c.id == row.id).values(
        metadata_state="UNAVAILABLE", fetched_at=now, refresh_due_at=None,
        **{c: None for c in METADATA_COLUMNS}, version=_sources.c.version + 1, updated_at=now))
    conn.execute(delete(_scores).where(_scores.c.source_id == row.id, _scores.c.inputs_ref == "METADATA_ONLY"))


def add_snapshot(conn: Connection, *, source_id: str, provider: str, run_id: str, video: VideoMetadata,
                 channel: ChannelInfo | None, now: datetime, retention_days: int) -> str:
    snapshot_id = new_ulid()
    conn.execute(insert(_snapshots).values(
        id=snapshot_id, source_id=source_id, provider=provider, run_id=run_id, observed_at=now,
        retain_until=now + timedelta(days=retention_days), views=video.views, likes=video.likes,
        comments=video.comments,
        channel_subscribers=channel.subscribers if channel else None,
        channel_views=channel.views if channel else None,
        channel_videos=channel.videos if channel else None,
        provider_metadata=None))
    return snapshot_id


def add_event(conn: Connection, *, run_id: str, account_id: str, source_id: str, status: str,
              filter_reason: str | None, matched_queries: list[str], first_query_index: int, page_index: int,
              position: int, now: datetime) -> str:
    event_id = new_ulid()
    conn.execute(insert(_events).values(
        id=event_id, run_id=run_id, account_id=account_id, source_id=source_id, intent="CLIP_SOURCE",
        status=status, filter_reason=filter_reason, matched_queries=matched_queries,
        first_query_index=first_query_index, page_index=page_index, position=position, created_at=now))
    return event_id


def previous_snapshot(conn: Connection, source_id: str, before: datetime, now: datetime) -> Any | None:
    """The latest retained observation of this Source before ``before`` (for VELOCITY between observations)."""
    return conn.execute(select(_snapshots).where(
        _snapshots.c.source_id == source_id, _snapshots.c.observed_at <= before, _snapshots.c.retain_until > now,
    ).order_by(_snapshots.c.observed_at.desc()).limit(1)).first()
