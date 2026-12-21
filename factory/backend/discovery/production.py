"""An explicitly requested local master. No network calls, Review decisions or publishing."""
from __future__ import annotations

from sqlalchemy import select

from factory.backend.core import ffmpeg
from factory.backend.database.models import Artifact, ContentItem, EditDocumentVersion, PipelineRun
from factory.backend.discovery import acquisition
from factory.backend.jobs.queue import JobSpec, enqueue_in
from factory.backend.jobs.retry import PermanentJobError
from factory.backend.jobs.states import ResourceClass
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review import service
from factory.backend.selection.transcript_view import token_of

STAGE = "discovery.prepare_review"
ACTOR = "policy:discovery-review-v1"


def schedule(conn, run, now):
    """In the S1 completion transaction, bind exactly one follow-up to the original run."""
    art = conn.execute(select(Artifact.__table__).where(
        Artifact.id == run["source_artifact_id"], Artifact.account_id == run["account_id"])).mappings().first()
    if not art:
        return
    record = art["producer"] or {}
    if record.get("tool") != "permitted-original-v1" or not record.get("review_clip"):
        return
    payload = {"account_id": run["account_id"], "pipeline_id": run["id"], "artifact_id": art["id"],
               "sha256": art["sha256"], "permission": record["permission"], "run_id": record["discovery_run_id"],
               "profile_id": record["profile_id"], "profile_version": record["profile_version"],
               "source_id": record["source_id"], "external_id": record["external_id"]}
    enqueue_in(conn, JobSpec(STAGE, ResourceClass.CPU, payload, account_id=run["account_id"],
                             pipeline_id=run["id"], max_attempts=3), now=now)


def _eligible(edit, rule):
    """Only whole, timed utterances with the requested words in this exact range."""
    rng = edit["range"]
    a, b = rng["start_us"], rng["end_us"]
    if not rule.min_seconds * 1_000_000 <= b - a <= rule.max_seconds * 1_000_000:
        return False
    first, last = rng["first_word"], rng["last_word"]
    words = {w["index"]: w for w in edit["words"]}
    if first < 0 or last < first or last - first >= len(words):
        return False
    if first and (first - 1 not in words or not words[first - 1]["text"].endswith((".", "!", "?", "…"))
                  or words[first - 1]["end_us"] > a):
        return False
    if last + 1 < edit["word_count"] and (last + 1 not in words or words[last + 1]["start_us"] < b):
        return False
    if last not in words or not words[last]["text"].endswith((".", "!", "?", "…")):
        return False
    seen = set()
    for i in range(first, last + 1):
        word = words.get(i)
        if not word or not a <= word["start_us"] < word["end_us"] <= b:
            return False
        seen.add(token_of(word["text"]))
    return all(token_of(term) in seen for term in rule.topic_words)


def _bound(conn, ctx):
    ctx.check_cancelled()
    p = ctx.payload
    _, item = acquisition._permit(conn, ctx, STAGE)
    account, pipeline = p["account_id"], p["pipeline_id"]
    row = conn.execute(select(Artifact.producer).join(
        PipelineRun, PipelineRun.source_artifact_id == Artifact.id).where(
        PipelineRun.account_id == account, PipelineRun.id == pipeline, PipelineRun.state == "COMPLETED",
        PipelineRun.client_request_sha256 == p["permission"], PipelineRun.created_by == "policy:permitted-original",
        Artifact.id == p["artifact_id"], Artifact.account_id == account, Artifact.sha256 == item.sha256,
        Artifact.artifact_class == "SOURCE_LOCAL", Artifact.state == "COMPLETE",
        Artifact.rights_class == item.rights_class, Artifact.rights_version == 1,
        Artifact.rights_attested_by == "policy:permitted-original")).first()
    if not row or not item.review_clip or row.producer.get("review_clip") != item.review_clip.model_dump(mode="json"):
        raise PermanentJobError("ORIGINAL_PERMISSION_CHANGED")
    clips = conn.execute(select(ContentItem.id, ContentItem.version, ContentItem.review_state,
                                ContentItem.current_edit_version_id, ContentItem.current_review_decision_id,
                                ContentItem.preview_state, ContentItem.suggestion_qa_state,
                                EditDocumentVersion.created_by, EditDocumentVersion.version_no)
                         .outerjoin(EditDocumentVersion, EditDocumentVersion.id == ContentItem.current_edit_version_id)
                         .where(ContentItem.account_id == account, ContentItem.pipeline_run_id == pipeline)
                         .order_by(ContentItem.rank)).all()
    return item.review_clip, clips


def prepare(ctx):
    """The immutable v1 and its render reservation commit together through S2."""
    account = ctx.payload["account_id"]
    paths = MediaPaths(ctx.settings.media_dir)
    with ctx.engine.connect() as conn:
        rule, clips = _bound(conn, ctx)
    for clip in clips:
        if clip.created_by == ACTOR and clip.version_no == 1:
            return {"clip_id": clip.id, "edit_id": clip.current_edit_version_id}
    if any(c.current_edit_version_id or c.current_review_decision_id or c.review_state != "NEW" for c in clips):
        return {"exception": "REVIEW_ALREADY_STARTED"}
    snapshot = [(c.id, c.version) for c in clips]

    def guard(conn):
        _, current = _bound(conn, ctx)
        if [(c.id, c.version) for c in current] != snapshot:
            raise PermanentJobError("REVIEW_ALREADY_STARTED")

    try:
        for clip in clips:
            if clip.preview_state != "READY" or clip.suggestion_qa_state != "PASS":
                continue
            edit = service.edit_view(ctx.engine, paths, account, clip.id)
            if edit["persisted"] or not _eligible(edit, rule):
                continue
            result = service.request_render(ctx.engine, paths, account, clip.id, edit_version_id=None,
                                            tools=ffmpeg.locate(ctx.settings.ffmpeg_candidates()),
                                            actor=ACTOR, fence=guard,
                                            seed_captions=isinstance(rule, acquisition.CaptionedReviewClip))
            return {"clip_id": clip.id, "edit_id": result["approval_render"]["edit_version_id"]}
    except service.ReviewError as exc:
        raise PermanentJobError(exc.code) from None
    return {"exception": "NO_MATCHING_UTTERANCE"}
