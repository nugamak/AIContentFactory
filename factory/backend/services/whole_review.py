"""Hand an exact, rights-checked Daily assembly to the normal Review queue."""
from pathlib import Path
from tempfile import NamedTemporaryFile

from sqlalchemy import select

from factory.backend.core import ffmpeg
from factory.backend.core.atomic import move_no_overwrite, sha256_file
from factory.backend.core.ids import hash_payload, new_ulid, utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Account, Artifact, ContentItem, EditDocumentVersion, PipelineRun
from factory.backend.jobs.retry import TransientJobError
from factory.backend.pipeline import prepare
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review import editdoc
from factory.backend.services import audit, daily_assembly, social_daily as daily

_artifacts = Artifact.__table__
_runs = PipelineRun.__table__
_items = ContentItem.__table__
_versions = EditDocumentVersion.__table__


def _intent(receipt):
    if receipt["audio"] == "take_dialogue_mix" and receipt.get("lines"):
        return "AUDIBLE"
    if receipt["audio"] == "silent_aac" and receipt["narration"] is None:
        return "INTENTIONAL_SILENCE"
    if receipt["audio"] == "recorded_narration" and receipt["narration"]:
        return "AUDIBLE"
    daily.fail("WHOLE_AUDIO_INTENT_MISMATCH")


def _source(conn, account, digest):
    return conn.execute(select(_artifacts).where(
        _artifacts.c.account_id == account, _artifacts.c.sha256 == digest,
        _artifacts.c.artifact_class == "SOURCE_LOCAL", _artifacts.c.state == "COMPLETE")).mappings().one_or_none()


def _check_file(path, receipt):
    if (not path.is_file() or path.stat().st_size != receipt["size_bytes"]
            or sha256_file(path) != receipt["sha256"]):
        daily.fail("WHOLE_SOURCE_CHANGED")


def _stage(paths, settings, account, job_id, existing, data, receipt):
    tools = ffmpeg.locate(settings.ffmpeg_candidates())
    if not tools or not tools.ffprobe:
        daily.fail("FFMPEG_MISSING", 503)
    rel = _stage_file(paths, account, job_id, existing, data, receipt)
    return rel, _probe_source(tools, paths.resolve_rel(account, rel))


def _stage_file(paths, account, job_id, existing, data, receipt):
    if existing is None:
        paths.resolve_rel(account, "src").mkdir(parents=True, exist_ok=True)
    rel = existing["rel_path"] if existing else paths.source_rel_path(job_id, ".mp4")
    destination = paths.resolve_rel(account, rel)
    if existing is None and not destination.exists():
        temp = None
        try:
            with NamedTemporaryFile(prefix=".whole-", suffix=".tmp", dir=destination.parent, delete=False) as handle:
                temp = Path(handle.name)
                handle.write(data)
            move_no_overwrite(temp, destination)
        except FileExistsError:
            pass  # Another request staged the same job. Verify the winner.
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
    _check_file(destination, receipt)
    return rel


def _probe_source(tools, destination):
    try:
        probe = prepare._probe(tools, destination)
        if not any(stream.get("codec_type") == "audio" for stream in probe.get("streams", [])):
            daily.fail("AUDIO_STREAM_MISSING")
        media = prepare.media_info_from_probe(probe)
    except prepare.PrepareFailed:
        daily.fail("WHOLE_SOURCE_MEDIA_INVALID")
    except TransientJobError:
        daily.fail("WHOLE_SOURCE_PROBE_TIMEOUT", 503)
    if media["duration_us"] != editdoc.WHOLE_DURATION_US:
        daily.fail("WHOLE_SOURCE_DURATION_INVALID")
    return media


def handoff(engine, settings, slug, entry_id, job_id, digest, audio_intent, *, rights_confirmed, actor="ui", fence=None):
    if rights_confirmed is not True:
        daily.fail("WHOLE_RIGHTS_REQUIRED", 422)
    paths = MediaPaths(settings.media_dir)
    with engine.connect() as conn:
        account = daily._account(conn, slug)
        packet = daily.production_packet(engine, slug, entry_id, connection=conn)
        receipt = daily_assembly.result(conn, account, packet, job_id)
        if receipt["sha256"] != digest or _intent(receipt) != audio_intent:
            daily.fail("WHOLE_ASSEMBLY_MISMATCH")
        entry = daily._entry(conn, account, entry_id)
        replay = _replay(conn, account, entry, job_id)
        if replay:
            return replay
        existing = _source(conn, account, digest)
        data = daily_assembly.output(conn, account, receipt)
    rel, media = _stage(paths, settings, account, job_id, existing, data, receipt)
    with write_transaction(engine) as conn:
        if fence is not None:
            fence(conn)
        if daily._account(conn, slug) != account:
            daily.fail("ACCOUNT_NOT_FOUND", 404)
        packet = daily.production_packet(engine, slug, entry_id, connection=conn)
        if daily_assembly.result(conn, account, packet, job_id) != receipt:
            daily.fail("WHOLE_ASSEMBLY_MISMATCH")
        entry = daily._entry(conn, account, entry_id)
        replay = _replay(conn, account, entry, job_id)
        if replay:
            return replay
        source = _source(conn, account, digest)
        if source != existing:
            daily.fail("WHOLE_SOURCE_CHANGED")
        return _create(conn, account, entry, job_id, receipt, audio_intent, rel, media, source, actor=actor)


def _replay(conn, account, entry, job_id, *, checked_receipt=None):
    if entry["run_id"] and entry["source_mode"] != "WHOLE":
        daily.fail("DAILY_RUN_ALREADY_BOUND")
    row = conn.execute(select(_items.c.id, _items.c.pipeline_run_id, _versions.c.id.label("edit_version_id"),
                              _versions.c.payload, _versions.c.payload_sha256)
        .join(_runs, _runs.c.id == _items.c.pipeline_run_id)
        .join(_versions, _versions.c.id == _items.c.current_edit_version_id)
        .where(_runs.c.client_request_id == f"whole-{job_id}", _runs.c.account_id == account, _items.c.account_id == account,
               _items.c.selection_source == editdoc.WHOLE_SOURCE)).mappings().one_or_none()
    if row is None:
        return None
    if row["payload"]["origin"]["entry_id"] != entry["id"] or row["payload"]["origin"]["assembly_job_id"] != job_id:
        daily.fail("DAILY_RUN_ALREADY_BOUND")
    if checked_receipt is not None:
        payload = row["payload"]
        if editdoc.payload_sha256(payload) != row["payload_sha256"]:
            daily.fail("WHOLE_ASSEMBLY_MISMATCH")
        source = _source(conn, account, checked_receipt["sha256"])
        if check_current(conn, account, payload, source, row["pipeline_run_id"]) != checked_receipt:
            daily.fail("WHOLE_ASSEMBLY_MISMATCH")
    return {"run_id": row["pipeline_run_id"], "item_id": row["id"], "edit_version_id": row["edit_version_id"]}


def _create(conn, account, entry, job_id, receipt, audio_intent, rel, media, source, *, actor):
    now = utcnow()
    digest = receipt["sha256"]
    rights = [frame["rights"] for frame in receipt["frames"]]
    if receipt.get("partner_banner"):
        rights.append(receipt["partner_banner"]["rights"])
    rights.extend(line["rights"] for line in receipt.get("lines", {}).values())
    if receipt["narration"]:
        rights.append(receipt["narration"]["rights"])
    if not rights or not set(rights) <= {"OWN", "LICENSED"}:
        daily.fail("WHOLE_RIGHTS_REQUIRED")
    classification = "LICENSED" if "LICENSED" in rights else "OWN"
    if source is None:
        source_id, rights_version = job_id, 1
        conn.execute(_artifacts.insert().values(
            id=source_id, account_id=account, artifact_class="SOURCE_LOCAL", state="COMPLETE",
            producer_key=f"whole:{job_id}", producer={"method": receipt["method"], "job_id": job_id},
            rel_path=rel, sha256=digest, size_bytes=receipt["size_bytes"], time_domain="SOURCE",
            original_name="reference-cut.mp4", media_info=media, retention_class="KEEP_WITH_RUN",
            rights_class=classification, rights_version=rights_version,
            rights_basis="Operator confirmed rights to the assembly for local review",
            rights_evidence_note=f"Local assembly receipt {job_id}, packet {receipt['packet_sha256']}",
            rights_attested_by=actor, rights_attested_at=now))
        audit.record(conn, actor=actor, action="rights.attested", entity_type="artifact", entity_id=source_id,
                     detail={"class": classification, "version": rights_version})
    else:
        if source["rights_class"] != classification or source["media_info"] != media:
            daily.fail("WHOLE_EXISTING_SOURCE_NEEDS_REVIEW")
        source_id, rights_version = source["id"], source["rights_version"]
    origin = {"method": receipt["method"], "entry_id": entry["id"], "assembly_job_id": job_id,
              "packet_sha256": receipt["packet_sha256"]}
    payload = editdoc.validate_whole({
        "kind": editdoc.WHOLE_KIND, "schema": editdoc.SCHEMA, "audio_intent": audio_intent, "origin": origin,
        "source": {"artifact_id": source_id, "sha256": digest},
        "range": {"start_us": 0, "end_us": editdoc.WHOLE_DURATION_US, "time_derivation_algo": editdoc.WHOLE_ALGO},
        "framing": {"policy": "FIT_BLUR"}, "captions": {"enabled": False}})
    title = entry["brief"]["scenario"][:200]
    result = create_whole(conn, account, job_id, title, payload, classification, rights_version, actor=actor)
    conn.execute(daily.entries.update().where(daily.entries.c.id == entry["id"]).values(
        run_id=result["run_id"], source_mode="WHOLE", source_sha256=digest, master=None))
    return result


def create_whole(conn, account, job_id, title, payload, classification, rights_version, *, actor="ui"):
    """Create the immutable whole-composition Review seed for an admitted source."""
    now = utcnow()
    run_id, item_id, edit_id = new_ulid(), new_ulid(), new_ulid()
    origin, source_id = payload["origin"], payload["source"]["artifact_id"]
    conn.execute(_runs.insert().values(
        id=run_id, account_id=account, producer="GENERATIVE", template="CHARACTER_SERIES", state="COMPLETED",
        title=title, source_artifact_id=source_id, config_snapshot={"whole": origin},
        rights_class_snapshot=classification, rights_version_snapshot=rights_version,
        requested_candidates=3, created_by="ui", finished_at=now,
        client_request_id=f"whole-{job_id}", client_request_sha256=hash_payload(payload)))
    conn.execute(_items.insert().values(
        id=item_id, account_id=account, pipeline_run_id=run_id, rank=1, source_start_us=0,
        source_end_us=editdoc.WHOLE_DURATION_US, label=title, reasons=[], order_value=0,
        selection_source=editdoc.WHOLE_SOURCE, framing_policy="FIT_BLUR",
        caption_preset_ref="", review_state="NEW", preview_state="PENDING", suggestion_qa_state="NOT_RUN",
        rights_class_snapshot=classification, rights_version_snapshot=rights_version))
    conn.execute(_versions.insert().values(
        id=edit_id, account_id=account, content_item_id=item_id, version_no=1, kind=editdoc.WHOLE_KIND,
        schema=editdoc.SCHEMA, payload=payload, payload_sha256=editdoc.payload_sha256(payload),
        source_artifact_id=source_id, created_by=actor))
    conn.execute(_items.update().where(_items.c.id == item_id).values(current_edit_version_id=edit_id))
    audit.record(conn, actor=actor, action="pipeline_run.created", entity_type="pipeline_run", entity_id=run_id,
                 detail=origin)
    return {"run_id": run_id, "item_id": item_id, "edit_version_id": edit_id}


def check_current(conn, account, payload, source, run_id):
    """Recheck the original grants and the current source attestation before render/approve."""
    origin = payload["origin"]
    if (source is None or source["state"] != "COMPLETE" or source["artifact_class"] != "SOURCE_LOCAL"
            or payload["source"] != {"artifact_id": source["id"], "sha256": source["sha256"]}
            or source["rights_class"] not in ("OWN", "LICENSED")):
        daily.fail("WHOLE_SOURCE_RIGHTS_CHANGED")
    run = conn.execute(select(_runs.c.source_artifact_id, _runs.c.rights_version_snapshot, _runs.c.config_snapshot)
                       .where(_runs.c.id == run_id, _runs.c.account_id == account)).one()
    if (run.source_artifact_id, run.rights_version_snapshot) != (source["id"], source["rights_version"]):
        daily.fail("WHOLE_SOURCE_RIGHTS_CHANGED")
    if origin["method"] in ("MUSE_MOCK", "SERVER_VIDEO_MOCK", "META_VIDEO"):
        from factory.backend.services.studio_muse import check_origin
        return check_origin(conn, account, payload, source, run_id)
    if origin["method"] == "AVATAR_MARK":
        from factory.backend.avatar.handoff import check_origin
        return check_origin(conn, account, payload, source, run_id)
    slug = conn.scalar(select(Account.slug).where(Account.id == account))
    entry = daily._entry(conn, account, origin["entry_id"])
    packet = daily.production_packet(conn.engine, slug, entry["id"], connection=conn)
    receipt = daily_assembly.result(conn, account, packet, origin["assembly_job_id"])
    if (run.config_snapshot.get("whole") != origin or receipt["sha256"] != source["sha256"]
            or receipt["packet_sha256"] != origin["packet_sha256"] or _intent(receipt) != payload["audio_intent"]):
        daily.fail("WHOLE_ASSEMBLY_MISMATCH")
    return receipt
