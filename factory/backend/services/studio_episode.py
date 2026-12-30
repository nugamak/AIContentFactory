"""Compile the saved seven-node local Studio lane into one ordinary Daily episode."""
from datetime import date, timedelta
from zoneinfo import ZoneInfo
import re
from typing import Annotated, Literal

from pydantic import Field, StrictInt, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from factory.backend.api.routes import creative
from factory.backend.core import comfy_wire
from factory.backend.core.ids import hash_payload
from factory.backend.creative import local_script
from factory.backend.creative.models import CreativeVersion
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact, Job
from factory.backend.jobs.control import kill_switch_engaged
from factory.backend.jobs.states import JobState
from factory.backend.services import daily_assembly, daily_comfy, daily_script, daily_tools
from factory.backend.services import social_daily as daily, story_workflow, studio_graph, whole_review

KIND = "studio_episode"
PIN = "studio_episode"
LOCAL_TIME = "studio_local_time"
CONTINUITY = local_script.NATURAL
VOICE = "piper-denis-ru/1"
LIMIT = 2**31 - 1


class Step(studio_graph.Closed):
    id: studio_graph.KEY
    kind: Literal["idea", "script", "frames", "video", "voice", "edit", "review"]
    position: studio_graph.Point
    setting: Literal["", "0", "1", "2"]
    note: Annotated[str, Field(max_length=100)]


class Board(studio_graph.Closed):
    flow_id: studio_graph.KEY
    revision: Annotated[StrictInt, Field(ge=1, le=LIMIT)]
    nodes: Annotated[list[Step], Field(min_length=7, max_length=7)]
    edges: Annotated[list[studio_graph.Edge], Field(min_length=6, max_length=6)]
    group: Annotated[list[studio_graph.KEY], Field(max_length=7)]

    @model_validator(mode="after")
    def check(self):
        ordered = {n.kind: n for n in self.nodes}
        if len(ordered) != 7 or len({n.id for n in self.nodes}) != 7:
            raise ValueError("DAILY_GRAPH_NODES")
        order = [ordered[k].id for k in story_workflow.LANE]
        if {(e.source, e.target) for e in self.edges} != set(zip(order, order[1:])):
            raise ValueError("DAILY_GRAPH_LINKS")
        if self.group and not any(self.group == order[i:i+len(self.group)] for i in range(7)):
            raise ValueError("DAILY_GRAPH_GROUP")
        for n in self.nodes:
            if (n.setting or "0") != {"script": "2", "video": "1"}.get(n.kind, "0"):
                raise ValueError("DAILY_GRAPH_OPTION")
            if n.kind == "idea":
                if (n.note.strip() != n.note or not re.fullmatch(local_script.RUSSIAN_TEXT, n.note)
                        or not re.search("[А-Яа-яЁё]", n.note)):
                    raise ValueError("DAILY_GRAPH_TOPIC")
            elif n.note:
                raise ValueError("DAILY_GRAPH_NOTES")
        return self


def _access(conn, slug):
    account = daily._account(conn, slug)
    if kill_switch_engaged(conn):
        daily.fail("SOCIAL_FACTORY_STOPPED")
    return account


def _policy(conn, account, spec):
    profile = daily._profile(conn, account)
    if profile is None and not spec["profile_version"]:
        return {"rights": "OWN", "evidence": "Studio original, user attested at launch, local Review only",
                "continuity": CONTINUITY, "wan_profile": daily_comfy.DETAIL, "captions": True,
                "writer_seed": 525394797, "partner_banner": None}
    plan = spec["plan"]
    if (not profile or not profile["enabled"] or profile["version"] != spec["profile_version"]
            or profile["second_local_time"] or profile["timezone"] != spec["timezone"]
            or profile["plan_id"] != plan["id"] or profile["plan_version"] != plan["version"]):
        daily.fail("DAILY_GRAPH_PROFILE_CHANGED")
    policy = profile["automation"]
    if (not policy or policy.get("continuity") != CONTINUITY or policy.get("wan_profile") != daily_comfy.DETAIL
            or policy.get("monetization") or policy.get("partner_banner") or policy["rights"] != "OWN"
            or not policy["captions"] or profile["topics"] != [spec["topic"]]):
        daily.fail("DAILY_GRAPH_PROFILE_INCOMPATIBLE")
    return policy


def _rows(account):
    cv = CreativeVersion
    return select(cv.document_id, cv.version, cv.digest, cv.payload).where(
        cv.kind == KIND, cv.account_id == account)


def _revision(conn, account, pin):
    row = conn.execute(_rows(account).where(CreativeVersion.document_id == pin["id"],
                                          CreativeVersion.version == pin["version"])).one_or_none()
    if not row:
        daily.fail("DAILY_GRAPH_NOT_FOUND", 404)
    if (row.digest != pin["sha256"] or row.digest != hash_payload(row.payload)
            or row.payload["account_id"] != account or row.payload["graph"]["flow_id"] != pin["id"]):
        daily.fail("DAILY_GRAPH_STALE")
    return row.payload


def _summary(row):
    d = row.payload
    if row.digest != hash_payload(d):
        daily.fail("DAILY_WORKFLOW_CORRUPT")
    return {**story_workflow._pin(row.document_id, row), **{k: d[k] for k in (
        "day", "timezone", "plan", "topic", "voice", "video", "profile_version", "graph", "account_id")}}


def history(engine, slug):
    with engine.connect() as conn:
        account = daily._account(conn, slug, active=False)
        versions = conn.execute(_rows(account).order_by(CreativeVersion.document_id,
                                                       CreativeVersion.version.desc()))
        plans = conn.execute(select(CreativeVersion.document_id, CreativeVersion.version,
                                    CreativeVersion.payload).where(
            CreativeVersion.account_id == account, CreativeVersion.kind == "plan").order_by(
            CreativeVersion.document_id, CreativeVersion.version.desc()))
        choices = [{"id": key, "version": version, "sha256": frozen["sha256"],
                    "name": frozen["document"]["plan"]["name"]}
                   for key, version, frozen in plans if story_workflow.eligible(frozen, VOICE)]
        profile = daily._profile(conn, account)
        return {"account_id": account, "timezone": daily._timezone(conn, slug),
                "profile_version": profile["version"] if profile else 0, "plans": choices,
                "versions": sorted(map(_summary, versions), key=lambda x: (x["day"], x["version"]), reverse=True)}


def _local(settings, voice):
    if not settings.gpu_enabled or not settings.desktop_cycle_sha or not settings.comfy_local_port:
        daily.fail("EPISODE_LOCAL_GPU_REQUIRED")
    if daily_tools.inspect_task(settings, "script")["state"] != "FILES_FOUND":
        daily.fail("DAILY_GRAPH_QWEN_REQUIRED")
    if daily_tools.inspect_task(settings, "video")["state"] != "LOCAL_ON_DEMAND":
        daily.fail("DAILY_GRAPH_WAN_REQUIRED")
    if daily_tools.inspect_task(settings, "voice")["voices"].get(voice) != "VERIFIED":
        daily.fail("EPISODE_PINNED_PIPER_REQUIRED")
    if daily_tools.inspect_task(settings, "edit")["state"] != "FILES_FOUND":
        daily.fail("FFMPEG_MISSING")
    daily_assembly._space(settings, settings.db_path.parent)


def save(engine, slug, body):
    if not body.confirmed or body.max_external_cost_usd_micros != 0:
        daily.fail("DAILY_CONFIRMATION_REQUIRED", 422)
    graph = body.graph.model_dump()
    topic = next(n["note"] for n in graph["nodes"] if n["kind"] == "idea")
    with write_transaction(engine) as conn:
        account = _access(conn, slug)
        frozen = daily._plan(conn, account, str(body.plan_id), body.plan_version)
        if frozen["sha256"] != body.plan_sha256 or daily._timezone(conn, slug) != body.timezone:
            daily.fail("DAILY_GRAPH_STALE")
        actor, voice = story_workflow.template(frozen)
        if voice != VOICE:
            daily.fail("EPISODE_PINNED_PIPER_REQUIRED")
        spec = {"schema": "studio-episode/1", "account_id": account, "day": str(body.day),
                "timezone": body.timezone, "profile_version": body.profile_version, "graph": graph,
                "plan": {"id": str(body.plan_id), "version": body.plan_version, "sha256": frozen["sha256"],
                         "name": frozen["document"]["plan"]["name"]},
                "topic": topic, "actor_sha256": hash_payload(actor["payload"]), "voice": voice,
                "writer_sha256": local_script.MODEL_SHA, "video": daily_comfy.DETAIL,
                "continuity": CONTINUITY, "external_cost_micros": 0, "output": "LOCAL_REVIEW"}
        spec["policy_sha256"] = hash_payload(_policy(conn, account, spec))
        key = graph["flow_id"]
        with Session(conn) as session:
            result = creative.append(session, account, KIND, key, body.expected_version, spec)
        row = conn.execute(_rows(account).where(CreativeVersion.document_id == key,
                            CreativeVersion.version == result["version"])).one()
        return _summary(row)


def _existing(conn, account, slug, spec, pin):
    from factory.backend.services import daily_episode

    entry = daily._entry_for_day(conn, account, spec["day"])
    if not entry:
        return None
    if entry["brief"].get(PIN) != pin:
        daily.fail("DAILY_DAY_ALREADY_PINNED")
    row = conn.execute(daily_episode._query(account, entry["id"])).mappings().one_or_none()
    if not row:
        daily.fail("DAILY_GRAPH_JOB_CHANGED")
    verify(row["payload"], account, slug, entry, spec, pin)
    return row


def _instant(spec, minute):
    return daily.scheduled_utc(f"{spec['day']}T{minute}", spec["timezone"])


def verify(p, account, slug, entry, spec, pin):
    minute = p["brief"].get(LOCAL_TIME)
    if (minute != entry["brief"].get(LOCAL_TIME)
            or (minute is not None and _instant(spec, minute) != entry["scheduled_at"])):
        daily.fail("DAILY_GRAPH_JOB_CHANGED")
    plan = spec["plan"]
    if (p["brief"].get(PIN) != pin or entry["brief"].get(PIN) != pin or entry["day"] != spec["day"]
            or entry["account_id"] != account or entry["profile_version"] != spec["profile_version"]
            or p["account"] != account or p["slug"] != slug or p["entry_id"] != entry["id"]
            or p["template_id"] != plan["id"] or p["template_version"] != plan["version"]
            or p["template_sha256"] != plan["sha256"] or p["profile_version"] != spec["profile_version"]
            or p["brief"]["topic"] != spec["topic"] or entry["brief"]["topic"] != spec["topic"]
            or hash_payload(p["policy"]) != spec["policy_sha256"] or spec["writer_sha256"] != local_script.MODEL_SHA
            or p.get("studio_grant") != {"rights_confirmed": True, "audio_intent": "AUDIBLE",
                                         "external_cost_micros": 0, "scope": "LOCAL_REVIEW"}):
        daily.fail("DAILY_GRAPH_JOB_CHANGED")


def fence(conn, ctx):
    p = ctx.payload
    pin = p["brief"].get(PIN)
    if not pin or "studio_grant" not in p:
        daily.fail("DAILY_GRAPH_JOB_CHANGED")
    spec = _revision(conn, p["account"], pin)
    entry = daily._entry(conn, p["account"], p["entry_id"])
    verify(p, p["account"], p["slug"], entry, spec, pin)
    if LOCAL_TIME in p["brief"]:
        if daily._timezone(conn, p["slug"]) != spec["timezone"]:
            daily.fail("SOCIAL_ACCOUNT_TIMEZONE_CHANGED")
        # Enforce the minute again on a manually requeued parent. Once released,
        # an interrupted run resumes the same work even after the start window.
        due = entry["scheduled_at"]
        now = daily.utcnow()
        if now < due:
            from factory.backend.workers.context import ResourceUnavailable
            raise ResourceUnavailable("DAILY_GRAPH_NOT_DUE", retry_after_s=max(1, int((due - now).total_seconds())))
        if (now - due > timedelta(hours=6) or str(now.astimezone(ZoneInfo(spec["timezone"])).date()) != spec["day"]):
            if not conn.scalar(select(Job.result).where(Job.id == ctx.lease.job_id, Job.account_id == p["account"])):
                daily.fail("DAILY_SLOT_EXPIRED")
    if not ctx.settings.gpu_enabled or not ctx.settings.desktop_cycle_sha:
        from factory.backend.workers.context import ResourceUnavailable
        raise ResourceUnavailable("EPISODE_LOCAL_GPU_REQUIRED", retry_after_s=30)
    if (p.get("cycle_sha256") != ctx.settings.desktop_cycle_sha
            or _policy(conn, p["account"], spec) != p["policy"]):
        daily.fail("DAILY_GRAPH_PROFILE_CHANGED")


def _receipt(row, local_time):
    if row["payload"]["brief"].get(LOCAL_TIME) != local_time:
        daily.fail("DAILY_GRAPH_TIME_CONFLICT")
    return {"job_id": row["id"], "entry_id": row["payload"]["entry_id"]}


def launch(engine, settings, slug, body, local_time=None):
    if not body.confirmed or not body.rights_confirmed or body.max_external_cost_usd_micros != 0:
        daily.fail("DAILY_CONFIRMATION_REQUIRED", 422)
    pin = body.pin.model_dump()
    with engine.connect() as conn:
        account = _access(conn, slug)
        spec = _revision(conn, account, pin)
        row = _existing(conn, account, slug, spec, pin)
        if row:
            return _receipt(row, local_time)
    due = _instant(spec, local_time) if local_time is not None else None
    _local(settings, spec["voice"])
    with write_transaction(engine) as conn:
        from factory.backend.services import daily_episode
        if _access(conn, slug) != account or _revision(conn, account, pin) != spec:
            daily.fail("DAILY_GRAPH_STALE")
        row = _existing(conn, account, slug, spec, pin)
        if row:
            return _receipt(row, local_time)
        policy = _policy(conn, account, spec)
        if hash_payload(policy) != spec["policy_sha256"] or daily._timezone(conn, slug) != spec["timezone"]:
            daily.fail("DAILY_GRAPH_PROFILE_CHANGED")
        if due is not None and due <= daily.utcnow():
            daily.fail("DAILY_GRAPH_TIME_PAST", 422)
        plan = spec["plan"]
        frozen = daily._plan(conn, account, plan["id"], plan["version"])
        actor, voice = story_workflow.template(frozen)
        if (spec.get("writer_sha256") != local_script.MODEL_SHA
                or frozen["sha256"] != plan["sha256"] or hash_payload(actor["payload"]) != spec["actor_sha256"]
                or voice != spec["voice"]):
            daily.fail("DAILY_GRAPH_STALE")
        day = date.fromisoformat(spec["day"])
        if spec["profile_version"]:
            profile = daily._profile(conn, account)
            if due is not None and profile["local_time"] != local_time:
                daily.fail("DAILY_GRAPH_PROFILE_TIME")
            entry = daily._new_entry(conn, account, profile, day, spec["timezone"])
        else:
            entry = daily._assign_once_in(conn, account, day, plan["id"], plan["version"], frozen,
                                          spec["timezone"], topic=spec["topic"])
        if entry["brief"]["topic"] != spec["topic"]:
            daily.fail("DAILY_GRAPH_STALE")
        brief = {**entry["brief"], PIN: pin}
        if due is not None:
            brief[LOCAL_TIME] = local_time
        conn.execute(daily.entries.update().where(daily.entries.c.id == entry["id"]).values(
            brief=brief, scheduled_at=due or entry["scheduled_at"]))
        entry = daily._entry(conn, account, entry["id"])
        job = daily_episode.enqueue_in_profile(conn, account, slug, entry, {"automation": policy, "version": spec["profile_version"]},
                                               studio_cycle=settings.desktop_cycle_sha)
        return {"job_id": job, "entry_id": entry["id"]}


def _children(conn, account, entry, progress):
    refs = [(progress.get("script_job"), daily_script.STAGE, None)]
    refs.extend((job, comfy_wire.STAGE, scene) for scene, job in progress.get("scenes", {}).items())
    refs.append((progress.get("assembly_job"), daily_assembly.STAGE, None))
    result = []
    for job, stage, scene in refs:
        if not job:
            continue
        row = conn.execute(select(Job.payload, Job.state, Job.attempts).where(
            Job.id == job, Job.account_id == account, Job.stage == stage)).one_or_none()
        if not row or row.payload.get("entry_id") != entry or (scene and row.payload.get("scene_id") != scene):
            daily.fail("EPISODE_CHILD_CHANGED")
        result.append({"job_id": job, "stage": stage, "state": row.state, "scene_id": scene,
                       "attempts": row.attempts})
    return result


def trace(engine, settings, slug, pin):
    from factory.backend.services import daily_episode

    with engine.connect() as conn:
        account = daily._account(conn, slug, active=False)
        spec = _revision(conn, account, pin)
        row = _existing(conn, account, slug, spec, pin)
        result = {"schema": "studio-episode-run/1", "account_id": account, "slug": slug, "pin": pin,
                  "state": "NOT_STARTED", "job_id": None, "entry_id": None, "children": [],
                  "phase": None, "review": None, "master": None, "master_sha256": None,
                  "local_session": bool(settings.gpu_enabled and settings.desktop_cycle_sha)}
        if not row:
            return result
        progress = row["result"] or {}
        entry_id = row["payload"]["entry_id"]
        result.update(state=row["state"], job_id=row["id"], attempts=row["attempts"], entry_id=entry_id,
                      phase=progress.get("phase"), plan_sha256=progress.get("plan_sha256"),
                      script_sha256=progress.get("script_sha256"), reason=daily_episode._view(row, {})["reason"],
                      children=_children(conn, account, entry_id, progress),
                      recordings=len(progress.get("lines", {})))
        minute = row["payload"]["brief"].get(LOCAL_TIME)
        if minute is not None:
            due = _instant(spec, minute)
            result.update(local_time=minute, scheduled_at=due.isoformat(),
                          awaiting_time=row["state"] == JobState.QUEUED and daily.utcnow() < due)
        if row["state"] != JobState.COMPLETED:
            return result
        entry = daily._entry(conn, account, entry_id)
        if (progress.get("phase") != "READY" or len(progress.get("scenes", {})) != 3
                or set(progress["scenes"]) != set(progress.get("lines", {})) or not progress.get("script_sha256")
                or set(progress["scenes"]) != set(progress.get("speech", {}))
                or entry["plan_sha256"] != progress.get("plan_sha256")
                or entry["plan_id"] != progress.get("plan_id") or not progress.get("assembly_job")
                or len(result["children"]) != 5 or any(c["state"] != JobState.COMPLETED for c in result["children"])):
            daily.fail("DAILY_GRAPH_JOB_CHANGED")
        packet = daily.production_packet(engine, slug, entry_id, connection=conn)
        receipt = daily_assembly.result(conn, account, packet, progress["assembly_job"])
        ref = whole_review._replay(conn, account, entry, progress["assembly_job"], checked_receipt=receipt)
        if not ref or ref != progress.get("review"):
            daily.fail("CUT_GRAPH_REVIEW_CHANGED")
        digest = conn.scalar(select(Artifact.sha256).where(
            Artifact.account_id == account, Artifact.content_item_id == ref["item_id"],
            Artifact.pipeline_run_id == ref["run_id"], Artifact.id == progress.get("master"),
            Artifact.artifact_class == "APPROVAL_RENDER", Artifact.state == "COMPLETE"))
        if not digest:
            daily.fail("CUT_GRAPH_REVIEW_CHANGED")
        return {**result, "review": ref, "master": progress["master"], "master_sha256": digest}
