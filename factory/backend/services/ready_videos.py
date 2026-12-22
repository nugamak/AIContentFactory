"""Account-scoped projection of completed masters explicitly assigned in Social Hub."""

from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore

from sqlalchemy import and_, func, select

from factory.backend.core import ffmpeg
from factory.backend.database.models import (
    Artifact, ContentItem, EditDocumentVersion, Job, PipelineRun, ReviewDecision,
)
from factory.backend.jobs import social_journal
from factory.backend.jobs.states import JobState
from factory.backend.review import master, service
from factory.backend.services.social_daily_tables import entries
from factory.backend.services.social_tables import events, links

_POSTERS = BoundedSemaphore(2)


def _recent(account):
    """Filter before ranking. A reservation alone loses older versions after a reschedule."""
    p = Job.payload
    deliveries = (
        select(
            links.c.id.label("destination"), Job.id.label("job_id"),
            Artifact.id.label("artifact_id"), Artifact.created_at.label("ready_at"),
            EditDocumentVersion.id.label("edit_id"),
            func.row_number().over(
                partition_by=(links.c.id, ContentItem.id, EditDocumentVersion.id, Artifact.id, Artifact.sha256),
                order_by=events.c.id.desc(),
            ).label("attempt"),
        )
        .select_from(Job)
        .join(events, and_(events.c.job_id == Job.id, events.c.kind == "SCHEDULED"))
        .join(links, and_(links.c.id == p["connection_id"].as_string(), links.c.account_id == account,
                          links.c.platform == p["platform"].as_string(),
                          links.c.external_id == p["external_id"].as_string()))
        .join(PipelineRun, and_(PipelineRun.id == Job.pipeline_id, PipelineRun.account_id == account,
                                PipelineRun.id == p["run_id"].as_string(),
                                PipelineRun.source_artifact_id == p["source_artifact_id"].as_string()))
        .join(ContentItem, and_(ContentItem.id == p["item_id"].as_string(), ContentItem.account_id == account,
                                ContentItem.pipeline_run_id == PipelineRun.id))
        .join(EditDocumentVersion, and_(EditDocumentVersion.id == p["edit_id"].as_string(),
                                        EditDocumentVersion.account_id == account,
                                        EditDocumentVersion.content_item_id == ContentItem.id,
                                        EditDocumentVersion.source_artifact_id == PipelineRun.source_artifact_id))
        .join(Artifact, and_(Artifact.id == p["artifact_id"].as_string(), Artifact.account_id == account,
                             Artifact.content_item_id == ContentItem.id, Artifact.pipeline_run_id == PipelineRun.id,
                             Artifact.sha256 == p["sha256"].as_string(),
                             Artifact.derived_from_id == PipelineRun.source_artifact_id,
                             Artifact.artifact_class == master.ARTIFACT_CLASS, Artifact.media_type == master.MEDIA_TYPE,
                             Artifact.producer[("params", "edit_payload_sha256")].as_string()
                             == EditDocumentVersion.payload_sha256))
        .where(Job.account_id == account, Job.stage == social_journal.STAGE,
               p["account_id"].as_string() == account, p["mode"].as_string() == "MOCK")
    ).subquery()
    d = deliveries.c
    return select(
        d.destination, d.job_id, d.artifact_id, d.edit_id, d.ready_at,
        func.row_number().over(partition_by=d.destination, order_by=(
            d.ready_at.desc(), d.artifact_id.desc(), d.edit_id.desc())).label("position"),
    ).where(d.attempt == 1).subquery()


def _cards(account):
    recent = _recent(account)
    r = recent.c
    return (
        select(
            r.destination, r.job_id, r.artifact_id, r.edit_id, r.ready_at,
            Artifact.sha256, Artifact.media_info, ContentItem.id.label("item_id"), ContentItem.label,
            ContentItem.current_edit_version_id, ContentItem.review_state, ReviewDecision.decision,
            EditDocumentVersion.kind, EditDocumentVersion.version_no, PipelineRun.id.label("run_id"), PipelineRun.title,
            entries.c.id.label("entry_id"), Job.state, Job.payload["scheduled_at"].as_string().label("scheduled_at"),
        )
        .select_from(recent)
        .join(Job, Job.id == r.job_id)
        .join(Artifact, Artifact.id == r.artifact_id)
        .join(EditDocumentVersion, EditDocumentVersion.id == r.edit_id)
        .join(ContentItem, ContentItem.id == Artifact.content_item_id)
        .join(PipelineRun, PipelineRun.id == Artifact.pipeline_run_id)
        .outerjoin(entries, and_(entries.c.account_id == account, entries.c.run_id == PipelineRun.id))
        .outerjoin(ReviewDecision, and_(
            ReviewDecision.id == ContentItem.current_review_decision_id,
            ReviewDecision.account_id == account, ReviewDecision.content_item_id == ContentItem.id,
            ReviewDecision.edit_version_id == r.edit_id,
            ReviewDecision.edit_payload_sha256 == EditDocumentVersion.payload_sha256,
            ReviewDecision.subject_artifact_id == Artifact.id, ReviewDecision.subject_artifact_sha256 == Artifact.sha256,
        ))
        .where(r.position <= 3).order_by(r.destination, r.position)
    )


def _review(row):
    if row.edit_id != row.current_edit_version_id:
        return None
    if row.review_state == "NEW" or row.decision == row.review_state:
        return row.review_state
    return None


def _file(engine, paths, account, row):
    try:
        path, digest = service.master_file(engine, paths, account, row.item_id, row.artifact_id)
    except service.ReviewError:
        return None
    return path if digest == row.sha256 else None


def _positive(value):
    return value if type(value) is int and value > 0 else None


def overview(engine, paths, account, slug, timezone, *, posters):
    with engine.connect() as conn:
        destinations = {
            row.id: {**row, "videos": []}
            for row in conn.execute(select(links.c.id, links.c.platform, links.c.external_id,
                                           links.c.label, links.c.auth_state)
                                    .where(links.c.account_id == account).order_by(links.c.id)).mappings()
        }
        rows = conn.execute(_cards(account)).all() if destinations else []
    available = {}
    for row in rows:
        if row.artifact_id not in available:
            available[row.artifact_id] = _file(engine, paths, account, row) is not None
        ok = available[row.artifact_id]
        info = row.media_info if isinstance(row.media_info, dict) else {}
        state = "SCHEDULED" if row.state == JobState.QUEUED else row.state
        destinations[row.destination]["videos"].append({
            "item_id": row.item_id, "item_kind": row.kind, "run_id": row.run_id, "edit_id": row.edit_id,
            "edit_version_no": row.version_no, "artifact_id": row.artifact_id, "sha256": row.sha256,
            "label": row.label, "ready_at": row.ready_at, "available": ok, "format": "mp4",
            "duration_us": _positive(info.get("duration_us")), "width": _positive(info.get("width")),
            "height": _positive(info.get("height")), "review_state": _review(row),
            "project": {"kind": "DAILY" if row.entry_id else "RUN",
                        "id": row.entry_id or row.run_id, "title": row.title},
            "poster_url": (f"/api/accounts/{slug}/social/ready-videos/{row.job_id}/poster"
                           if ok and posters else None),
            "delivery": {"mode": "MOCK", "state": state, "job_id": row.job_id,
                         "scheduled_at": row.scheduled_at, "confirmed_at": None},
        })
    return {"account_slug": slug, "timezone": timezone, "destinations": list(destinations.values())}


def poster(engine, paths, account, job_id, tools):
    """One local video frame. No durable derivative, file path input, or queue operation."""
    with engine.connect() as conn:
        row = conn.execute(_cards(account).where(Job.id == job_id)).one_or_none()
    path = _file(engine, paths, account, row) if row else None
    unavailable = service.ReviewError("POSTER_UNAVAILABLE", "Poster unavailable.", 404)
    if path is None or tools is None:
        raise unavailable
    with _POSTERS, TemporaryDirectory(prefix="factory-poster-") as tmp:
        target = Path(tmp) / "frame.jpg"
        try:
            result = ffmpeg.run(tools.ffmpeg, [
                "-nostdin", "-v", "error", "-protocol_whitelist", "file", "-threads", "1",
                "-f", "mov", "-i", str(path), "-map", "0:v:0", "-frames:v", "1", "-an",
                "-vf", "scale=384:384:force_original_aspect_ratio=decrease:force_divisible_by=2",
                "-threads", "1", "-q:v", "3", "-update", "1", str(target),
            ], timeout=8)
            if result.ok and 0 < target.stat().st_size <= 512 * 1024:
                return target.read_bytes()
        except OSError:
            pass
    raise unavailable
