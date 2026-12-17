"""Queue local edits of licensed references. Only a completed lease exposes a result."""
import re
import shutil
import tempfile
from pathlib import Path

from sqlalchemy import func, select

from factory.backend.core.ids import sha256_hex
from factory.backend.creative import reference_cut as cuts
from factory.backend.creative import returned_take
from factory.backend.creative.models import CreativeReference
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Job
from factory.backend.jobs.queue import JobSpec, enqueue_in
from factory.backend.jobs.states import JobState, ResourceClass
from factory.backend.pipeline.storage import daily_cut_prefix
from factory.backend.review.service import ReviewError
from factory.backend.services import social_daily as daily
from factory.backend.services import daily_dialogue, daily_template
from factory.backend.services.take_cache import TakeCache
from factory.backend.workers.handlers import register

STAGE = "creative.daily.assembly"
MAX_RESULT = 64 * 1024 * 1024
UNSUCCESSFUL = {JobState.FAILED, JobState.CANCELLED, JobState.DEAD_LETTER}


def _jobs(account, entry_id):
    return select(Job.id, Job.state, Job.result, Job.payload, Job.idempotency_key, Job.last_error).where(
        Job.account_id == account, Job.stage == STAGE, Job.payload["entry_id"].as_string() == entry_id)


def _latest(conn, query):
    return conn.execute(query.order_by(Job.created_at.desc(), Job.id.desc()).limit(1)).one_or_none()


def _grant(payload):
    narration = payload["narration"]
    if narration:
        return narration["digest"], narration["rights"], narration["evidence"]
    return None


def _validate(conn, packet, payload, *, prepare=False):
    if packet["packet_sha256"] != payload["packet_sha256"]:
        daily.fail("CUT_PACKET_STALE")
    if payload.get("caption_position", "bottom") not in cuts.CAPTION_Y:
        daily.fail("CUT_CAPTION_POSITION_INVALID", 422)
    imported = cuts.validate_selection(conn, packet["account_slug"], packet, payload["choices"], _grant(payload),
                            push_in_shots=payload.get("push_in_shots", ()), lines=payload.get("lines", ()),
                            partner_banner=payload.get("partner_banner"))
    if "cadence" in payload and (payload["cadence"] != cuts.SMOOTH_CADENCE or len(imported) != 3
                                 or len(payload["choices"]) != 3 or payload.get("push_in_shots")):
        daily.fail("CUT_CADENCE_INPUT_CHANGED", 422)
    if prepare and imported:
        payload["returned_takes"] = imported
    elif imported != payload.get("returned_takes", {}):
        daily.fail("CUT_TAKE_CHANGED")


def _verify_binding(receipt, packet, payload):
    if returned_take.bindings(receipt.get("frames", [])) != payload.get("returned_takes", {}):
        daily.fail("CUT_OUTPUT_CHANGED")
    banner = payload.get("partner_banner")
    if receipt.get("partner_banner") != (cuts.banner_receipt(banner) if banner else None):
        daily.fail("CUT_OUTPUT_CHANGED")
    if receipt.get("cadence") != payload.get("cadence"):
        daily.fail("CUT_OUTPUT_CHANGED")
    if receipt.get("caption_position", "bottom") != payload.get("caption_position", "bottom"):
        daily.fail("CUT_OUTPUT_CHANGED")
    expected_lines = {line["scene_id"]: (line["digest"], line["caption"], line["rights"], sha256_hex(line["evidence"].strip()))
                      for line in payload.get("lines", ())}
    actual_lines = {key: (line["sha256"], line["caption"], line["rights"], line["permission_evidence_sha256"])
                    for key, line in receipt.get("lines", {}).items()}
    if expected_lines != actual_lines:
        daily.fail("CUT_OUTPUT_CHANGED")
    if (receipt.get("schema") != "factory.reference-cut.v1" or receipt.get("method") != "LOCAL_REFERENCE_EDIT"
            or any(receipt.get(k) != packet[k] for k in ("account_slug", "entry_id", "plan_sha256", "packet_sha256"))
            or [frame.get("sha256") for frame in receipt.get("frames", [])] != payload["choices"]
            or any(frame.get("camera_effect") != ("push_in_2d" if shot["number"] in payload.get("push_in_shots", ()) else None)
                   for frame, shot in zip(receipt.get("frames", []), packet["shots"]))
            or receipt.get("narration", None) is not None and not isinstance(receipt["narration"], dict)
            or (receipt.get("narration") or {}).get("sha256") != (payload.get("narration") or {}).get("digest")):
        daily.fail("CUT_OUTPUT_CHANGED")


def _dto(row):
    if not row:
        return {"job_id": None, "state": "NOT_STARTED", "receipt": None, "error_code": None}
    match = re.fullmatch(r"(?:ReviewError: )?((?:CUT|DAILY|SOCIAL)_[A-Z0-9_]+)", row.last_error or "")
    error = match[1] if match else "CUT_JOB_FAILED" if row.state in {JobState.FAILED, JobState.DEAD_LETTER} else None
    return {"job_id": row.id, "state": row.state, "receipt": row.result if row.state == JobState.COMPLETED else None,
            "error_code": error}


def options(engine, settings, slug, entry_id):
    packet = daily.production_packet(engine, slug, entry_id)
    with engine.connect() as conn:
        shots, dimensions = cuts.selection_options_with_dimensions(conn, slug, packet)
        speech = daily_dialogue.directions(conn, settings, slug, packet)
        for shot, direction in zip(shots, packet["shots"], strict=True):
            if shot["scene_id"] in speech:
                shot["speech"] = speech[shot["scene_id"]]
            if dialogue := direction["dialogue"].strip():
                shot["saved_dialogue"] = dialogue
        account = daily._account(conn, slug)
        entry = daily._entry(conn, account, entry_id)
        launch = daily_template.edit_quote(conn, settings, entry, packet) if daily_template.is_template(entry) else None
        current = {shot["scene_id"]: shot for shot in shots}
        history = []
        rows = conn.execute(select(Job.id, Job.result, Job.payload).join(daily.entries,
            daily.entries.c.id == Job.payload["entry_id"].as_string()).where(
            Job.account_id == account, daily.entries.c.account_id == account, daily.entries.c.plan_id == packet["plan_id"],
            Job.stage == STAGE, Job.state == JobState.COMPLETED).order_by(Job.created_at.desc(), Job.id.desc()).limit(30))
        for row in rows:
            if not row.result or not row.result.get("segments"):
                continue
            try:
                original = daily.production_packet(engine, slug, row.payload["entry_id"], connection=conn)
                _validate(conn, original, row.payload)
                _verify_binding(row.result, original, row.payload)
            except ReviewError:
                continue
            lines = {line["scene_id"]: line for line in row.payload.get("lines", [])}
            restored = {}
            for frame in row.result["frames"]:
                shot = current.get(frame["scene_id"])
                if (not shot or shot["direction_sha256"] != frame["direction_sha256"]
                        or not any(o["digest"] == frame["sha256"] for o in shot["options"])):
                    continue
                line = lines.get(shot["scene_id"])
                restored[shot["scene_id"]] = {"digest": frame["sha256"], "push_in": bool(frame.get("camera_effect")), "line": line}
            saved = {"job_id": row.id, "entry_id": row.payload["entry_id"], "takes": restored,
                     "narration": row.payload.get("narration"),
                     "current_entry": row.payload["entry_id"] == entry_id}
            if row.payload.get("partner_banner"):
                saved["partner_banner"] = row.payload["partner_banner"]
            if row.payload.get("caption_position"):
                saved["caption_position"] = row.payload["caption_position"]
            if row.payload.get("cadence"):
                saved["cadence"] = row.payload["cadence"]
            history.append(saved)
    result = {"packet_sha256": packet["packet_sha256"], "dimensions": dimensions, "shots": shots,
              "narration_options": [], "history": history}
    if launch is not None:
        result["template_preflight"] = launch
    return result


def compare_prop(engine, slug, entry_id, packet_sha, scene, grant_sha, take_sha, prop_sha, media):
    """Serve a member of a verified input/output pair, never a free reference lookup."""
    with engine.connect() as conn:
        packet = daily.production_packet(engine, slug, entry_id, connection=conn)
        if packet["packet_sha256"] != packet_sha:
            daily.fail("CUT_PACKET_STALE")
        shots = cuts.selection_options(conn, slug, packet)
        options = next((s["options"] for s in shots if s["scene_id"] == scene), [])
        if not any(o.get("source_prop_sha256") == prop_sha and o["digest"] == take_sha
                   and o.get("grant_sha256") == grant_sha for o in options):
            daily.fail("CUT_TAKE_UNAVAILABLE", 404)
        account = daily._account(conn, slug)
        # Recheck both even for an image request. A withdrawn or damaged take
        # must not leave a plausible-looking comparison behind.
        pair = {}
        for kind, digest, mime in (("prop", prop_sha, "image/png"), ("take", take_sha, "video/mp4")):
            data = conn.scalar(select(CreativeReference.data).where(
                CreativeReference.account_id == account, CreativeReference.digest == digest,
                CreativeReference.media_type == mime, func.length(CreativeReference.data) <= 4 * 1024 * 1024))
            if not data or sha256_hex(data) != digest:
                daily.fail("CUT_REFERENCE_CHANGED")
            pair[kind] = data
        return pair[media]


def attach_take(engine, slug, entry_id, grant):
    with write_transaction(engine) as conn:
        packet = daily.production_packet(engine, slug, entry_id, connection=conn)
        shots = cuts.selection_options(conn, slug, packet)
        shot = next((s for s in shots if s["scene_id"] == grant["scene_id"]), None)
        if not shot:
            daily.fail("CUT_PACKET_STALE")
        return returned_take.attach(conn, daily._account(conn, slug), packet["packet_sha256"], shot, grant)


def withdraw_take(engine, slug, entry_id, body):
    with write_transaction(engine) as conn:
        packet = daily.production_packet(engine, slug, entry_id, connection=conn)
        if packet["packet_sha256"] != body["packet_sha256"]:
            daily.fail("CUT_PACKET_STALE")
        return returned_take.withdraw(conn, daily._account(conn, slug), packet["packet_sha256"],
                                      body["scene_id"], body["digest"], body["grant_sha256"])


def status(engine, slug, entry_id, job_id=None):
    packet = daily.production_packet(engine, slug, entry_id)
    with engine.connect() as conn:
        query = _jobs(daily._account(conn, slug), entry_id)
        row = _latest(conn, query.where(Job.id == job_id) if job_id else query)
        if job_id and not row:
            daily.fail("CUT_JOB_NOT_FOUND", 404)
        dto = _dto(row)
        if dto["receipt"]:
            try:
                _validate(conn, packet, row.payload)
                _verify_binding(row.result, packet, row.payload)
            except ReviewError as error:
                dto.update(receipt=None, error_code=error.code)
        return dto


def enqueue(engine, slug, entry_id, body, *, fence=None, settings=None):
    if body["confirmed"] is not True:
        daily.fail("CUT_RIGHTS_CONFIRMATION_REQUIRED", 422)
    with write_transaction(engine) as conn:
        if fence is not None:
            fence(conn)
        packet = daily.production_packet(engine, slug, entry_id, connection=conn)
        return request_in(conn, packet, body, settings=settings)


def request_in(conn, packet, body, *, approved=False, settings=None):
    if body["confirmed"] is not True:
        daily.fail("CUT_RIGHTS_CONFIRMATION_REQUIRED", 422)
    slug, entry_id = packet["account_slug"], packet["entry_id"]
    account = daily._account(conn, slug)
    entry = daily._entry(conn, account, entry_id)
    if daily_template.is_template(entry):
        if approved or settings is None:
            daily.fail("CUT_TEMPLATE_LOCAL_ONLY")
        quote = daily_template.edit_quote(conn, settings, entry, packet)
        if quote["blocker"]:
            daily.fail(quote["blocker"])
        if body.get("preflight_sha256") != quote["preflight_sha256"]:
            daily.fail("CUT_TEMPLATE_PREFLIGHT_CHANGED")
    payload = {"account_slug": slug, "account_id": account, "entry_id": entry_id,
               "packet_sha256": body["packet_sha256"], "choices": body["choices"], "narration": body["narration"]}
    if body.get("cadence") is not None:
        payload["cadence"] = body["cadence"]
    if body.get("push_in_shots"):
        payload["push_in_shots"] = sorted(set(body["push_in_shots"]))
    if body.get("lines"):
        payload["lines"] = sorted(body["lines"], key=lambda line: line["scene_id"])
    if banner := body.get("partner_banner"):
        payload["partner_banner"] = {key: value for key, value in banner.items()
                                     if not (key == "width_percent" and value == 60
                                             or key in {"motion", "color_recipe"} and value is None)}
    if body.get("caption_position", "bottom") != "bottom":
        payload["caption_position"] = body["caption_position"]
    previous = body.get("previous_job_id")
    if previous:
        payload["previous_job_id"] = previous
    _validate(conn, packet, payload, prepare=True)
    if approved:
        _check_approved(conn, slug, packet, payload)
    spec = JobSpec(STAGE, ResourceClass.CPU, payload, account_id=account)
    query = _jobs(account, entry_id)
    existing = conn.execute(query.where(Job.idempotency_key == spec.key())).one_or_none()
    if existing:
        if existing.state == JobState.COMPLETED and existing.result:
            _verify_binding(existing.result, packet, payload)
        return _dto(existing)
    latest = _latest(conn, query)
    if latest and latest.state not in UNSUCCESSFUL | {JobState.COMPLETED}:
        daily.fail("CUT_JOB_IN_PROGRESS")
    if previous and (not latest or latest.id != previous or latest.state not in UNSUCCESSFUL):
        daily.fail("CUT_JOB_CHANGED")
    job = enqueue_in(conn, spec)
    return _dto(conn.execute(query.where(Job.id == job.job_id)).one())


def _check_approved(conn, slug, packet, payload):
    _, shots, _, _ = cuts._context(conn, slug, packet)
    expected = {shot["scene_id"]: direction["dialogue"].strip()
                for shot, direction in zip(shots, packet["shots"], strict=True)}
    if set(payload.get("returned_takes", {})) != expected.keys():
        daily.fail("EPISODE_APPROVED_TAKES_REQUIRED", 422)
    captions = {line["scene_id"]: line["caption"] for line in payload.get("lines", ())}
    if not all(expected.values()) or expected != captions or payload["narration"]:
        daily.fail("EPISODE_APPROVED_DIALOGUE_REQUIRED", 422)


def _space(settings, directory):
    reserve = int(settings.disk_critical_gb * 1024**3)
    # Encoded segments, assembled file, DB blob and SQLite journal.
    if shutil.disk_usage(directory).free < reserve + MAX_RESULT * 4:
        daily.fail("CUT_INSUFFICIENT_SPACE")


@register(STAGE)
def render(ctx):
    p = ctx.lease.payload
    slug = p["account_slug"]
    packet = daily.production_packet(ctx.engine, slug, p["entry_id"])
    with ctx.engine.connect() as conn:
        daily._fenced(conn, ctx.lease)
        _validate(conn, packet, p)
    ctx.check_cancelled()
    _space(ctx.settings, ctx.temp_dir)
    _space(ctx.settings, ctx.settings.db_path.parent)
    with tempfile.TemporaryDirectory(dir=ctx.temp_dir, prefix=daily_cut_prefix(ctx.lease.job_id)) as directory:
        out = Path(directory) / "output"
        cache = TakeCache(ctx.engine, p["account_id"], ctx.lease.job_id, STAGE)
        receipt = cuts.create_cut(ctx.settings, ctx.engine, slug, packet, p["choices"], out,
                                  narration_grant=_grant(p), cancel=ctx.cancel, push_in_shots=p.get("push_in_shots", ()),
                                  lines=p.get("lines", ()), cache=cache,
                                  caption_position=p.get("caption_position", "bottom"),
                                  **({"cadence": p["cadence"]} if "cadence" in p else {}),
                                  **({"partner_banner": p["partner_banner"]} if p.get("partner_banner") else {}))
        _verify_binding(receipt, packet, p)
        path = out / "cut" / "reference-cut.mp4"
        if not 0 < receipt["size_bytes"] == path.stat().st_size <= MAX_RESULT:
            daily.fail("CUT_OUTPUT_SIZE_INVALID")
        data = path.read_bytes()
        if sha256_hex(data) != receipt["sha256"]:
            daily.fail("CUT_OUTPUT_CHANGED")
    ctx.check_cancelled()
    with write_transaction(ctx.engine) as conn:
        daily._fenced(conn, ctx.lease)
        _validate(conn, packet, p)
        cache.persist(conn)
        blob = CreativeReference.__table__
        where = (blob.c.account_id == p["account_id"], blob.c.digest == receipt["sha256"])
        if not conn.scalar(select(blob.c.digest).where(*where)):
            conn.execute(blob.insert().values(account_id=p["account_id"], digest=receipt["sha256"],
                                              data=data, media_type="video/mp4"))
    return receipt


def _completed(conn, account, packet, job_id):
    row = conn.execute(_jobs(account, packet["entry_id"]).where(Job.id == job_id)).one_or_none()
    if not row:
        daily.fail("CUT_JOB_NOT_FOUND", 404)
    if row.state != JobState.COMPLETED or not row.result:
        daily.fail("CUT_RESULT_UNAVAILABLE")
    _validate(conn, packet, row.payload)
    _verify_binding(row.result, packet, row.payload)
    return row


def result(conn, account, packet, job_id):
    return _completed(conn, account, packet, job_id).result


def output(conn, account, receipt):
    blob = CreativeReference.__table__
    where = (blob.c.account_id == account, blob.c.digest == receipt["sha256"], blob.c.media_type == "video/mp4")
    size = conn.scalar(select(func.length(blob.c.data)).where(*where))
    if not size or size != receipt["size_bytes"] or size > MAX_RESULT:
        daily.fail("CUT_OUTPUT_CHANGED")
    data = conn.scalar(select(blob.c.data).where(*where))
    if sha256_hex(data) != receipt["sha256"]:
        daily.fail("CUT_OUTPUT_CHANGED")
    return data


def _audio_sources(conn, slug, row):
    receipt = row.result
    narration = cuts._narration(conn, slug, _grant(row.payload), with_bytes=True)
    if (narration[1] if narration else None) != receipt["narration"]:
        daily.fail("CUT_OUTPUT_CHANGED")
    lines = cuts._lines(conn, slug, receipt["frames"], row.payload.get("lines", ()), with_bytes=True)
    if {key: {**audio[1], "caption": caption} for key, (audio, caption) in lines.items()} != receipt.get("lines", {}):
        daily.fail("CUT_OUTPUT_CHANGED")

    sources = []
    if narration:
        blob, facts = narration
        sources.append(({"file":"narration.wav", "kind":"narration", "start_us":0, **facts}, blob))
    for frame in receipt["frames"]:
        scene = frame["scene_id"]
        if scene in lines:
            (blob, facts), _ = lines[scene]
            sources.append(({
                "file":f"dialogue-{frame['shot']:02d}.wav", "kind":"dialogue", "scene_id":scene,
                "start_us":frame["start_s"] * 1_000_000, **facts,
            }, blob))
    if not sources:
        daily.fail("CUT_AUDIO_SOURCES_UNAVAILABLE")
    return sources


def banner_preview(engine, slug, entry_id, job_id):
    """Read the exact PNG bound to a completed assembly."""
    with engine.connect() as conn:
        packet = daily.production_packet(engine, slug, entry_id, connection=conn)
        account = daily._account(conn, slug)
        row = _completed(conn, account, packet, job_id)
        grant = row.payload.get("partner_banner")
        if not grant:
            daily.fail("CUT_BANNER_UNAVAILABLE", 404)
        return cuts._banner(conn, slug, grant, with_bytes=True)


def download_parts(engine, slug, entry_id, job_id, *, include_audio_sources=False):
    """Read the verified assembly and optionally its original, permitted recordings."""
    with engine.connect() as conn:
        packet = daily.production_packet(engine, slug, entry_id, connection=conn)
        account = daily._account(conn, slug)
        row = _completed(conn, account, packet, job_id)
        data = output(conn, account, row.result)
        sources = _audio_sources(conn, slug, row) if include_audio_sources else ()
        return row.result, data, sources
