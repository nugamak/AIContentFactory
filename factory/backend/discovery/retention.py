"""Retention for third-party YouTube data (spec §29A Route A, DECISIONS FA-YOUTUBE).

Stored YouTube API data about content the Factory does not own is refreshed
or deleted within 30 days. Phase 5 deletes (a refresh would spend quota on
data nobody asked for); a Source found again by a later run is refreshed by
that run. The purge removes data that would expire within the configured
margin, so nothing outlives its 30 days while the factory is running.

PURGED (third-party data)
* SourceMetricSnapshot rows at retain_until (observed_at + 30 days).
* SourceScore rows at expires_at (never later than their inputs).
* Source provider metadata at refresh_due_at: title, channel ID and name,
  publish time, duration, description, tags, thumbnail URL and the other
  provider fields, plus the provider-reported licence evidence. The row
  stays, marked PURGED.

KEPT (the Factory's own records)
* Source identity: provider, video ID, canonical URL, first_seen_at and the
  rights status (always UNKNOWN in Phase 5).
* DiscoveryRun (what was asked, when, by whom, counts, warnings),
  DiscoveryEvent (which account's run found which Source, with the
  profile's own query text and the result position), the quota ledger and
  ai_calls (hashes and usage, never prompt or answer text).

Nothing cascades: rows are deleted or cleared by explicit statements in
short batches, and one audit row records each purge that changed anything.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Connection, Engine, delete, select, update

from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.core.logging import get_logger
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Source, SourceMetricSnapshot, SourceScore
from factory.backend.discovery.config import YouTubeConfig
from factory.backend.discovery.sources import METADATA_COLUMNS
from factory.backend.services import audit

log = get_logger(__name__)

STAGE = "discovery.retention"
ACTOR = "policy:retention"
BATCH = 500

_sources = Source.__table__
_snapshots = SourceMetricSnapshot.__table__
_scores = SourceScore.__table__


def cutoff(cfg: YouTubeConfig, now: datetime) -> datetime:
    return now + timedelta(hours=cfg.retention.purge_margin_hours)


def due_counts(engine: Engine, cfg: YouTubeConfig, now: datetime | None = None) -> dict[str, int]:
    from sqlalchemy import func

    limit = cutoff(cfg, now or utcnow())
    with engine.connect() as conn:
        return {
            "scores": conn.execute(select(func.count()).select_from(_scores)
                                   .where(_scores.c.expires_at <= limit)).scalar_one(),
            "snapshots": conn.execute(select(func.count()).select_from(_snapshots)
                                      .where(_snapshots.c.retain_until <= limit)).scalar_one(),
            "source_metadata": conn.execute(select(func.count()).select_from(_sources).where(
                _sources.c.metadata_state == "AVAILABLE", _sources.c.refresh_due_at <= limit)).scalar_one(),
        }


def purge(engine: Engine, cfg: YouTubeConfig, *, now: datetime | None = None, actor: str = ACTOR) -> dict[str, Any]:
    """Delete or clear everything due by ``now + margin``. Safe to run any time, any number of times.

    Short batches; every batch that changes something writes its own audit row
    in the same transaction (§123A: never a change without its row). The rows of
    one purge share a ``purge_id``.
    """
    now = now or utcnow()
    limit = cutoff(cfg, now)
    purge_id = new_ulid()
    totals = {"scores": 0, "snapshots": 0, "source_metadata": 0}

    def audited(conn: Connection, kind: str, n: int) -> None:
        totals[kind] += n
        if n:
            audit.record(conn, actor=actor, action="discovery.retention.purge", entity_type="RETENTION",
                         entity_id="youtube", detail={kind: n, "purge_id": purge_id, "cutoff": limit.isoformat(),
                                                      "retention_days": cfg.retention.days})

    while True:
        with write_transaction(engine) as conn:
            ids = conn.execute(select(_scores.c.id).where(_scores.c.expires_at <= limit).limit(BATCH)).scalars().all()
            if ids:
                conn.execute(delete(_scores).where(_scores.c.id.in_(ids)))
            audited(conn, "scores", len(ids))
        if len(ids) < BATCH:
            break
    while True:
        with write_transaction(engine) as conn:
            ids = conn.execute(select(_snapshots.c.id).where(_snapshots.c.retain_until <= limit)
                               .limit(BATCH)).scalars().all()
            if ids:
                conn.execute(delete(_snapshots).where(_snapshots.c.id.in_(ids)))
            audited(conn, "snapshots", len(ids))
        if len(ids) < BATCH:
            break
    while True:
        with write_transaction(engine) as conn:
            ids = conn.execute(select(_sources.c.id).where(
                _sources.c.metadata_state == "AVAILABLE", _sources.c.refresh_due_at <= limit)
                .limit(BATCH)).scalars().all()
            if ids:
                # A score made from this metadata must not outlive it, whatever its own expiry says.
                conn.execute(delete(_scores).where(_scores.c.source_id.in_(ids),
                                                   _scores.c.inputs_ref == "METADATA_ONLY"))
                conn.execute(update(_sources).where(_sources.c.id.in_(ids)).values(
                    metadata_state="PURGED", refresh_due_at=None, **{c: None for c in METADATA_COLUMNS},
                    version=_sources.c.version + 1, updated_at=now))
            audited(conn, "source_metadata", len(ids))
        if len(ids) < BATCH:
            break
    if any(totals.values()):
        log.info("discovery.retention.purged", **totals)
    return {**totals, "cutoff": limit.isoformat()}
