"""Send a finished exact Avatar source through the existing whole Review contract."""
from sqlalchemy import select

from factory.backend.avatar import service as avatar
from factory.backend.core.ids import hash_payload
from factory.backend.database.base import write_transaction
from factory.backend.database.models import ContentItem, PipelineRun
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review import editdoc, openedit
from factory.backend.services import social_daily, whole_review

_runs, _items = PipelineRun.__table__, ContentItem.__table__


def submit(engine, settings, account, job_id, digest):
    paths = MediaPaths(settings.media_dir)
    with engine.connect() as conn:
        job, source = avatar.completed(conn, account, job_id)
        if source["sha256"] != digest or job["payload"]["seconds"] != 15:
            raise avatar.AvatarError("AVATAR_FULL_SOURCE_REQUIRED", 422)
        if (source["rights_class"],source["rights_version"]) != (job["payload"]["rights"],1):
            raise avatar.AvatarError("AVATAR_RIGHTS_CHANGED")
        avatar.file_verified(paths, account, source)
        attested = source["rights_version"]
    runtime_sha = openedit.runtime_sha(settings.openedit_manifest)
    if runtime_sha is None:
        raise avatar.AvatarError("OPENEDIT_RUNTIME_UNAVAILABLE", 503)
    try:
        openedit.runtime(settings.openedit_manifest, runtime_sha, lambda: None)
    except openedit.OpenEditError as exc:
        raise avatar.AvatarError("OPENEDIT_RUNTIME_UNAVAILABLE", 503) from exc
    with write_transaction(engine) as conn:
        current, current_source = avatar.completed(conn, account, job_id)
        if current_source != source or current["payload"] != job["payload"] or current_source["rights_version"] != attested:
            raise avatar.AvatarError("AVATAR_ARTIFACT_CHANGED")
        existing = conn.execute(select(_runs.c.id, _items.c.id.label("item_id"), _items.c.current_edit_version_id)
            .join(_items,_items.c.pipeline_run_id == _runs.c.id)
            .where(_runs.c.account_id == account,_runs.c.client_request_id == f"whole-{job_id}",
                   _items.c.account_id == account)).mappings().one_or_none()
        if existing:
            return {"run_id":existing["id"],"item_id":existing["item_id"],
                    "edit_version_id":existing["current_edit_version_id"],"replayed":True}
        origin = {"method":"AVATAR_MARK","job_id":job_id,"recipe_sha256":hash_payload(job["payload"])}
        payload = editdoc.validate_whole({
            "schema":editdoc.SCHEMA, "kind":editdoc.WHOLE_KIND, "audio_intent":"AUDIBLE", "origin":origin,
            "source":{"artifact_id":source["id"],"sha256":digest},
            "range":{"start_us":0,"end_us":editdoc.WHOLE_DURATION_US,"time_derivation_algo":editdoc.WHOLE_ALGO},
            "framing":{"policy":"FIT_BLUR"},"captions":{"enabled":False},
            "openedit":{"options":openedit.Options(safe_zone="shorts").model_dump(),
                        "runtime_sha256":runtime_sha,"rights_version":attested}})
        result = whole_review.create_whole(conn, account, job_id, job["payload"]["character_name"], payload,
                                           source["rights_class"],attested)
        return {**result,"replayed":False}


def check_origin(conn, account, payload, source, run_id):
    """Reuse whole Review's source rights fence and additionally check generation and consent provenance."""
    origin = payload["origin"]
    try:
        row, expected = avatar.completed(conn, account, origin["job_id"])
        recipe = row["payload"]
        character = avatar.character_revision(conn, account, recipe["character_id"], recipe["character_version"])
        avatar._audio(conn, account, recipe["audio_sha256"], recipe["seconds"])
        if character["digest"] != recipe["character_sha256"] or recipe["rights_confirmed"] is not True:
            raise avatar.AvatarError("AVATAR_ORIGIN_CHANGED")
    except avatar.AvatarError as exc:
        social_daily.fail(exc.code)
    run = conn.execute(select(_runs.c.client_request_id).where(
        _runs.c.id == run_id, _runs.c.account_id == account)).scalar_one()
    if (expected["id"],expected["sha256"],recipe["rights"],origin["recipe_sha256"],run) != (
            source["id"],source["sha256"],source["rights_class"],hash_payload(recipe),f"whole-{row['id']}"):
        social_daily.fail("AVATAR_ORIGIN_CHANGED")
