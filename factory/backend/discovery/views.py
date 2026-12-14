"""What the Control Center sees of Discovery (spec §7, §14A, §29A Route A).

* Raw public metrics are shown as reported, with provider and observed time.
* Derived scores are never shown as values: the views carry each
  component's status, level (HIGH / MEDIUM / LOW) and reason codes only.
  The numbers stay internal and only order the list (FA-YOUTUBE).
* Rights status is always present; UNKNOWN is shown as UNKNOWN.
* Text from YouTube is passed through as plain data; the UI renders it as
  text, never as HTML. Provider error text never reaches a view.
* Everything is scoped to one account: a run, its events and its scores are
  read only through that account's run.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, func, select

from factory.backend.database.models import (
    DiscoveryEvent,
    DiscoveryRun,
    Job,
    QuotaLedgerEntry,
    Source,
    SourceMetricSnapshot,
    SourceScore,
)
from factory.backend.discovery.config import RankingConfig
from factory.backend.discovery.ranking import KINDS, order_score

_runs = DiscoveryRun.__table__
_events = DiscoveryEvent.__table__
_sources = Source.__table__
_snapshots = SourceMetricSnapshot.__table__
_scores = SourceScore.__table__
_ledger = QuotaLedgerEntry.__table__
_jobs = Job.__table__

WAITING_JOB_STATES = ("QUEUED", "RETRY_SCHEDULED", "WAITING_RESOURCE", "LEASED")


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def display_state(state: str, job_state: str | None) -> str:
    """The stored run state, refined by its job: a RUNNING run whose job waits is waiting to resume."""
    if state == "RUNNING" and job_state in ("QUEUED", "RETRY_SCHEDULED", "WAITING_RESOURCE"):
        return "WAITING_RETRY"
    return state


def run_quota(conn: Connection, run_ids: list[str]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = defaultdict(lambda: {"search_calls": 0, "units": 0})
    if not run_ids:
        return {}
    rows = conn.execute(select(_ledger.c.run_id, _ledger.c.bucket, func.sum(_ledger.c.units)).where(
        _ledger.c.run_id.in_(run_ids), _ledger.c.outcome != "NOT_SENT").group_by(_ledger.c.run_id, _ledger.c.bucket))
    for run_id, bucket, units in rows:
        out[run_id]["search_calls" if bucket == "SEARCH" else "units"] += int(units or 0)
    return dict(out)


def run_view(row: Any, job_state: str | None, quota: dict[str, int] | None) -> dict[str, Any]:
    ranking = row.ranking or {}
    return {
        "id": row.id, "profile_id": row.profile_id, "intent": row.intent, "provider": row.provider,
        "trigger": row.trigger, "requested_by": row.requested_by, "profile_version": row.profile_version,
        "state": display_state(row.state, job_state), "data_origin": row.data_origin,
        "created_at": _iso(row.created_at), "started_at": _iso(row.started_at), "finished_at": _iso(row.finished_at),
        "attempts": row.attempts,
        "error": {"code": row.error_code, "message": row.error_message} if row.error_code else None,
        "warnings": list(row.warnings or []), "counts": dict(row.counts or {}),
        "ranking": {"ai_state": ranking.get("ai_state"), "ai_reason": ranking.get("ai_reason"),
                    "ai_calls": ranking.get("ai_calls"), "version": ranking.get("version")} if ranking else None,
        "quota": quota or {"search_calls": 0, "units": 0},
        "queries": list((row.params or {}).get("profile", {}).get("queries", [])),
    }


def list_runs(conn: Connection, account_id: str, *, limit: int = 20, profile_id: str | None = None) -> list[dict]:
    query = select(_runs, _jobs.c.state.label("job_state")).outerjoin(_jobs, _jobs.c.id == _runs.c.job_id).where(
        _runs.c.account_id == account_id)
    if profile_id is not None:
        query = query.where(_runs.c.profile_id == profile_id)
    rows = conn.execute(query.order_by(_runs.c.created_at.desc(), _runs.c.id.desc()).limit(limit)).all()
    quota = run_quota(conn, [r.id for r in rows])
    return [run_view(r, r.job_state, quota.get(r.id)) for r in rows]


def one_run(conn: Connection, account_id: str, run_id: str) -> dict[str, Any] | None:
    row = conn.execute(select(_runs, _jobs.c.state.label("job_state")).outerjoin(_jobs, _jobs.c.id == _runs.c.job_id)
                       .where(_runs.c.id == run_id, _runs.c.account_id == account_id)).first()
    if row is None:
        return None
    result = run_view(row, row.job_state, run_quota(conn, [run_id]).get(run_id))
    if row.data_origin == "LOCAL_IMPORT":
        result["local_topic"] = row.params.get("local_topic")
        from factory.backend.database.models import PipelineRun
        original = row.params["local_artifact_id"]
        result["local_pipeline_id"] = conn.scalar(select(PipelineRun.id).where(
            PipelineRun.account_id == account_id, PipelineRun.source_artifact_id == original,
            PipelineRun.source_upload_id == original))
    return result


def _component(score: Any) -> dict[str, Any]:
    return {"kind": score.score_kind, "status": score.status, "level": score.level, "basis": score.inputs_ref,
            "reasons": list(score.reasons or []), "computed_at": _iso(score.computed_at),
            "expires_at": _iso(score.expires_at), "scorer_version": score.scorer_version}


def _source(row: Any, now: datetime) -> dict[str, Any]:
    """A Source as the page sees it. Metadata past refresh_due_at is shown as purged even if the purge job has
    not run yet (factory stopped, kill switch): nothing is displayed beyond its 30 days (spec §29A)."""
    expired = row.metadata_state == "AVAILABLE" and (row.refresh_due_at is None or row.refresh_due_at <= now)
    state = "PURGED" if expired else row.metadata_state
    shown = state == "AVAILABLE"
    meta = (row.provider_metadata or {}) if shown else {}
    evidence = (row.rights_evidence or {}) if shown else {}
    return {
        "id": row.id, "provider": row.provider, "external_id": row.external_id, "url": row.canonical_url,
        "metadata_state": state, "title": row.title if shown else None,
        "channel_title": row.channel_title if shown else None, "channel_id": row.channel_id if shown else None,
        "published_at": _iso(row.published_at) if shown else None,
        "duration_seconds": None if not shown or row.duration_us is None else row.duration_us // 1_000_000,
        "thumbnail_url": meta.get("thumbnail_url"), "live_broadcast_content": meta.get("live_broadcast_content"),
        "first_seen_at": _iso(row.first_seen_at), "fetched_at": _iso(row.fetched_at),
        "refresh_due_at": _iso(row.refresh_due_at),
        "rights": {"status": row.rights_status,
                   "evidence": {"license": evidence.get("license"), "observed_at": evidence.get("observed_at"),
                                "kind": evidence.get("kind")} if evidence else None},
    }


def _metrics(snap: Any | None) -> dict[str, Any] | None:
    if snap is None:
        return None
    return {"provider": snap.provider, "observed_at": _iso(snap.observed_at), "retain_until": _iso(snap.retain_until),
            "views": snap.views, "likes": snap.likes, "comments": snap.comments,
            "channel_subscribers": snap.channel_subscribers}


def run_results(conn: Connection, account_id: str, run_id: str, cfg: RankingConfig, now: datetime) -> dict[str, Any]:
    """The run's Sources: kept ones in ranked order, then filtered and unavailable ones."""
    rows = conn.execute(select(_events).where(_events.c.run_id == run_id, _events.c.account_id == account_id)).all()
    source_ids = [r.source_id for r in rows]
    scores: dict[str, list[Any]] = defaultdict(list)
    snaps: dict[str, Any] = {}
    sources: dict[str, Any] = {}
    if source_ids:
        sources = {row.id: row for row in conn.execute(select(_sources).where(_sources.c.id.in_(source_ids)))}
        for s in conn.execute(select(_scores).where(_scores.c.run_id == run_id, _scores.c.source_id.in_(source_ids),
                                                    _scores.c.expires_at > now)):
            scores[s.source_id].append(s)
        for snap in conn.execute(select(_snapshots).where(_snapshots.c.run_id == run_id,
                                                          _snapshots.c.source_id.in_(source_ids),
                                                          _snapshots.c.retain_until > now)):
            snaps[snap.source_id] = snap
    kept, filtered, unavailable = [], [], []
    for r in rows:
        item = {
            "event": {"status": r.status, "filter_reason": r.filter_reason, "matched_queries": list(r.matched_queries),
                      "first_query_index": r.first_query_index, "page": r.page_index, "position": r.position},
            "source": _source(sources[r.source_id], now),
            "metrics": _metrics(snaps.get(r.source_id)),
            "components": [_component(s) for s in sorted(scores.get(r.source_id, []),
                                                         key=lambda s: KINDS.index(s.score_kind))],
        }
        order = order_score(cfg, [(s.score_kind, s.status, s.value) for s in scores.get(r.source_id, [])])
        target = kept if r.status == "KEPT" else filtered if r.status == "FILTERED_OUT" else unavailable
        target.append((order, (r.first_query_index, r.page_index, r.position), item))
    kept.sort(key=lambda t: (-t[0], t[1]))
    filtered.sort(key=lambda t: t[1])
    unavailable.sort(key=lambda t: t[1])
    return {"kept": [t[2] for t in kept], "filtered": [t[2] for t in filtered],
            "unavailable": [t[2] for t in unavailable]}

