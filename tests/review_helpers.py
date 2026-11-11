"""Shared S2.1 test harness: a COMPLETED S1 run whose items carry a real CANDIDATE_POOL lineage.

The run goes through the real prepare / transcribe / select / rank transitions (the S1.3 harness, so the pool, the rank
checkpoint and the ContentItems are the real ones); then each item gets a committed SUGGESTION_PREVIEW file and row,
``preview_state`` READY and technical QA PASS, and the run becomes COMPLETED at QUALITY_CHECKS, as S1.4 / S1.5 leave it.
S2.1 never decodes media, so the preview bytes are owned test bytes."""

from __future__ import annotations

import hashlib

from sqlalchemy import select, update
from test_pipeline_prepare import jobs_of
from test_pipeline_rank import fanned_out, items_of

from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Account, Artifact, ContentItem, PipelineRun
from factory.backend.jobs.queue import JobQueue
from factory.backend.pipeline.storage import MediaPaths


def completed_run(env, **kw):
    """(run id, items in rank order) of a COMPLETED run ready for review. ``kw`` reaches the S1.3 harness (``doc``,
    ``media_file`` for a real source)."""
    settings, engine, account_id = env
    run_id, _out, _transcript = fanned_out(env, **kw)
    for job in jobs_of(engine, run_id, "s1.preview"):
        JobQueue(engine).cancel(job["id"], reason="test: S1.4 is simulated")
    paths = MediaPaths(settings.media_dir)
    now = utcnow()
    with write_transaction(engine) as conn:
        for item in items_of(engine, run_id):
            data = f"suggestion preview {item['id']}".encode()
            artifact_id = new_ulid()
            rel = paths.run_rel_path(run_id, artifact_id, ".mp4")
            path = paths.resolve_rel(account_id, rel)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            conn.execute(Artifact.__table__.insert().values(
                id=artifact_id, account_id=account_id, pipeline_run_id=run_id, content_item_id=item["id"],
                artifact_class="SUGGESTION_PREVIEW", state="COMPLETE", producer_key=f"preview:{item['id']}",
                rel_path=rel, sha256=hashlib.sha256(data).hexdigest(), size_bytes=len(data), media_type="video/mp4",
                time_domain="CLIP", producer={"tool": "test"}, media_info={}, retention_class="KEEP_WITH_RUN",
                created_at=now, updated_at=now, version=1))
            conn.execute(update(ContentItem.__table__).where(ContentItem.id == item["id"]).values(
                preview_state="READY", suggestion_preview_artifact_id=artifact_id, suggestion_qa_state="PASS",
                suggestion_qa_findings=[{"layer": "technical", "result": "PASS", "reasons": []}]))
        conn.execute(update(PipelineRun.__table__).where(PipelineRun.id == run_id).values(
            state="COMPLETED", stage="QUALITY_CHECKS", finished_at=now))
    return run_id, items_of(engine, run_id)


def other_account(engine, account_id: str) -> str:
    with engine.connect() as c:
        return c.execute(select(Account.id).where(Account.id != account_id).limit(1)).scalar_one()


def run_snapshot(engine, run_id: str) -> dict:
    with engine.connect() as c:
        return dict(c.execute(select(PipelineRun.__table__).where(PipelineRun.id == run_id)).mappings().one())


def s1_fields(item: dict) -> tuple:
    """What S2 must never change on an item."""
    return (item["source_start_us"], item["source_end_us"], item["rank"], item["pool_candidate_id"], item["label"],
            item["reasons"], item["order_value"], item["preview_state"], item["suggestion_preview_artifact_id"],
            item["suggestion_qa_state"], item["suggestion_qa_findings"], item["framing_policy"],
            item["caption_preset_ref"], item["transcript_artifact_id"], item["rights_class_snapshot"])
