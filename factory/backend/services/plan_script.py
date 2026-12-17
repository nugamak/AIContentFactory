"""Draft three shots or revise a single pinned shot. No calendar or creative writes."""
import json
import re
from hashlib import sha256

from sqlalchemy import select

from factory.backend.core.ids import hash_payload
from factory.backend.creative import local_script as model
from factory.backend.creative.models import CreativeVersion
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Job
from factory.backend.jobs.control import kill_switch_engaged
from factory.backend.jobs.queue import JobSpec, enqueue_in
from factory.backend.jobs.states import JobState, ResourceClass
from factory.backend.services import daily_script, scene_skill, social_daily as daily
from factory.backend.workers.handlers import register

STAGE = "creative.plan.script"
SCHEMA = "factory.storyboard.proposal.v1"


def _source_current(conn, account, request):
    if not scene_skill.current(conn, account, request.get("skill")):
        return False
    source = request["source"]
    if source["mode"] != "scene":
        return True
    latest = conn.scalar(select(CreativeVersion.version).where(
        CreativeVersion.account_id == account, CreativeVersion.kind == "plan",
        CreativeVersion.document_id == source["plan_id"]).order_by(CreativeVersion.version.desc()).limit(1))
    return latest == source["plan_version"]


def _context(conn, account, request):
    scene_skill.verify(conn, account, request)
    source = request["source"]
    context = {"просьба автора": request["instruction"]}
    if source["mode"] == "scene":
        frozen = daily._plan(conn, account, source["plan_id"], source["plan_version"])
        plan = frozen["document"]["plan"]
        if frozen["sha256"] != source["plan_sha256"]:
            daily.fail("DAILY_PLAN_CHANGED")
        if (plan["language"] != "ru" or plan.get("second_character")
                or [s["duration"] for s in plan["shots"]] != [5, 5, 5]):
            daily.fail("SCRIPT_SINGLE_CAST_RU_THREE_SHOTS_REQUIRED", 422)
        shots = []
        for number, shot in enumerate(plan["shots"], 1):
            scene = shot.get("scene_id") or f"legacy:{source['plan_id']}:{source['plan_version']}:{number}"
            if scene == source["scene_id"]:
                context["номер изменяемой сцены"] = number
            shots.append({key: shot[key] for key in ("scene", "action", "dialogue")})
        if "номер изменяемой сцены" not in context:
            daily.fail("SCRIPT_SCENE_CHANGED", 409)
        context.update({"сюжет": plan["goal"], "сцены": shots})
        actor, version = plan["character"]["id"], plan["character"]["version"]
    else:
        actor, version = source["character_id"], source["character_version"]
    # Recheck both the selected and current identity even when reading an old result.
    query = select(CreativeVersion.payload).where(
        CreativeVersion.account_id == account, CreativeVersion.kind == "character",
        CreativeVersion.document_id == actor)
    pinned = conn.scalar(query.where(CreativeVersion.version == version))
    current = conn.scalar(query.order_by(CreativeVersion.version.desc()).limit(1))
    if not pinned or any(row["person"] != "fictional" for row in (pinned, current)):
        daily.fail("SCRIPT_FICTIONAL_CHARACTER_REQUIRED", 422)
    context["персонаж"] = pinned["name"]
    context["черты"] = pinned["traits"]
    raw = json.dumps(context, ensure_ascii=False, sort_keys=True)
    if len(raw) > 5000:
        daily.fail("SCRIPT_CONTEXT_TOO_LARGE", 422)
    return raw


def _jobs(account):
    return select(Job.id, Job.state, Job.payload, Job.result, Job.last_error, Job.idempotency_key).where(
        Job.account_id == account, Job.stage == STAGE)


def _runtime(enabled):
    profile = model.runtime_status()
    reason = "SCRIPT_GPU_DISABLED" if not enabled else profile["reason"]
    return {"model_available": enabled and profile["available"], "unavailable_reason": reason}


def _scope(conn, account, slug, payload):
    if (account != payload["account_id"] or slug != payload["account_slug"]
            or payload["model_sha256"] != model.MODEL_SHA or payload["schema"] != SCHEMA):
        daily.fail("SCRIPT_JOB_CHANGED")
    raw = _context(conn, account, payload["request"])
    if sha256(raw.encode()).hexdigest() != payload["context_sha256"]:
        daily.fail("SCRIPT_JOB_CHANGED")
    return raw


def _prompt(raw):
    context = json.loads(raw)
    instruction = context.pop("просьба автора")
    if "сцены" in context:
        # A one-item grammar can make the model copy item 1 from an example array.
        # Supply just the target as input. Keep the entire revision for validation.
        selected = context.pop("номер изменяемой сцены")
        original = context.pop("сцены")[selected - 1]
        context["кадр"] = selected
        context["исходная ситуация"] = f'{original["scene"]}. {original["action"]}'
        context["прежняя реплика"] = original["dialogue"]
    return json.dumps(context, ensure_ascii=False) + "\nЗадача автора: " + instruction


def _validate(payload, shots, raw):
    single = payload["request"]["source"]["mode"] == "scene"
    model.validate_shots({"shots": shots}, count=1 if single else 3)
    if single:
        def words(shot):
            return tuple(tuple(re.findall(r"\w+", shot[k].casefold())) for k in ("action", "dialogue"))
        if any(words(shots[0]) == words(prior) for prior in json.loads(raw)["сцены"]):
            model.refuse("SCRIPT_REPEATS_STORYBOARD")
    elif len({s["action"] for s in shots}) < 2:
        model.refuse("SCRIPT_REPEATS_STORYBOARD")


def _dto(conn, slug, account, row, enabled):
    dto = _runtime(enabled)
    if row is None:
        return {**dto, "state": "NOT_STARTED", "job_id": None}
    p = row.payload
    raw = _scope(conn, account, slug, p)
    dto.update(state=row.state, job_id=row.id, request=p["request"])
    if p["request"]["source"]["mode"] == "scene":
        # Old proposals stay readable. Recompute eligibility even on a replay.
        dto["source_current"] = _source_current(conn, account, p["request"])
    if row.state == JobState.COMPLETED:
        value = row.result
        if (not isinstance(value, dict) or value.get("input_sha256") != hash_payload(p)
                or value.get("model_sha256") != model.MODEL_SHA or value.get("runner_sha256") != model.RUNNER_SHA
                or value.get("proposal_sha256") != hash_payload({k:v for k,v in value.items() if k != "proposal_sha256"})):
            daily.fail("SCRIPT_RESULT_CHANGED")
        try:
            _validate(p, value.get("shots"), raw)
        except ValueError:
            daily.fail("SCRIPT_RESULT_CHANGED")
        dto["proposal"] = value
    elif row.state in daily_script.UNSUCCESSFUL:
        dto["error_code"] = daily_script._code(row.last_error, "SCRIPT_JOB_FAILED")
    return dto


def status(engine, slug, job_id, *, gpu_enabled):
    with engine.connect() as conn:
        account = daily._account(conn, slug)
        row = conn.execute(_jobs(account).where(Job.id == job_id)).one_or_none() if job_id else None
        if job_id and not row:
            daily.fail("SCRIPT_JOB_NOT_FOUND", 404)
        return _dto(conn, slug, account, row, gpu_enabled)


def enqueue(engine, slug, request, *, gpu_enabled):
    with write_transaction(engine) as conn:
        account = daily._account(conn, slug)
        digest = sha256(_context(conn, account, request).encode()).hexdigest()
        payload = dict(account_id=account, account_slug=slug, schema=SCHEMA, request=request,
                       model_sha256=model.MODEL_SHA, context_sha256=digest)
        query = _jobs(account)
        spec = JobSpec(STAGE, ResourceClass.GPU, payload, account_id=account, max_attempts=1)
        existing = conn.execute(query.where(Job.idempotency_key == spec.key())).one_or_none()
        if existing:
            return _dto(conn, slug, account, existing, gpu_enabled)
        if not _source_current(conn, account, request):
            daily.fail("SCRIPT_SOURCE_SUPERSEDED", 409)
        if previous := request.get("previous_job_id"):
            old = conn.execute(query.where(Job.id == previous)).one_or_none()
            if not old or old.state not in daily_script.UNSUCCESSFUL or old.payload["context_sha256"] != digest or (
                    old.payload["request"]["source"] != request["source"]
                    or old.payload["request"].get("skill") != request.get("skill")):
                daily.fail("SCRIPT_JOB_CHANGED")
        if kill_switch_engaged(conn):
            daily.fail("SOCIAL_FACTORY_STOPPED")
        runtime = _runtime(gpu_enabled)
        if not runtime["model_available"]:
            daily.fail(runtime["unavailable_reason"] or "SCRIPT_RUNTIME_UNAVAILABLE")
        job = enqueue_in(conn, spec)
        return _dto(conn, slug, account, conn.execute(query.where(Job.id == job.job_id)).one(), gpu_enabled)


@register(STAGE)
def generate(ctx):
    p = ctx.lease.payload

    def current():
        ctx.check_cancelled()
        with ctx.engine.connect() as conn:
            daily._fenced(conn, ctx.lease)
            account = daily._account(conn, p["account_slug"])
            raw = _scope(conn, account, p["account_slug"], p)
            if not _source_current(conn, account, p["request"]):
                model.refuse("SCRIPT_SOURCE_SUPERSEDED")
            return raw

    if not ctx.settings.gpu_enabled:
        model.refuse("SCRIPT_GPU_DISABLED")
    raw = current()
    one = p["request"]["source"]["mode"] == "scene"
    direction = (
        "Перепиши один заданный кадр по просьбе автора. Ровно один объект в shots. Не копируй исходную реплику."
        if one else "Придумай три связанные сцены по просьбе автора. Начало, изменение, результат.")
    system = ("Ты сценарист оригинального ролика. " + direction +
              " Каждая сцена длится пять секунд. Верни JSON с массивом shots. Для каждой сцены напиши "
              "scene — место, action — одно видимое действие, dialogue — естественная фраза рассказчика "
              "из трёх-пяти слов о том, что видно в этой сцене. Свяжи слова в предложение. "
              "Каждое поле короче 85 знаков. Только русский язык, кириллица. Без брендов и известных людей.")
    seed = int(hash_payload(p)[:8], 16) & 0x7fffffff
    with ctx.gpu():
        current()
        with model.open_server(cancel=ctx.cancel) as server:
            shots = server.complete(system, _prompt(raw), seed, ctx.cancel, count=1 if one else 3)
    current()
    _validate(p, shots, raw)
    result = dict(input_sha256=hash_payload(p), model=model.MODEL, model_sha256=model.MODEL_SHA,
                  model_revision=model.REVISION, runner_sha256=model.RUNNER_SHA, seed=seed, shots=shots)
    return {**result, "proposal_sha256": hash_payload(result)}
