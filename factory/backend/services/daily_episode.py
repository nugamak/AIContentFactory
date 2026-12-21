"""Orchestrate one local Daily episode on the existing durable jobs table."""

from datetime import date
from difflib import SequenceMatcher
from functools import partial
import re
from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.orm import Session

from factory.backend.api.routes.creative import compile_checked
from factory.backend.avatar import service as avatar, speech
from factory.backend.core import comfy_wire, ffmpeg
from factory.backend.core.ids import hash_payload, sha256_hex
from factory.backend.creative import reference_cut
from factory.backend.creative.contracts import Plan
from factory.backend.creative.models import CreativeReference, CreativeVersion
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Job
from factory.backend.jobs.queue import JobSpec, enqueue_in
from factory.backend.jobs.states import JobState, ResourceClass
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review import service as review
from factory.backend.services import daily_assembly, daily_comfy, daily_dialogue, daily_script, studio_episode, studio_graph, whole_review
from factory.backend.services import social_daily as daily, story_workflow
from factory.backend.workers.context import ResourceUnavailable
from factory.backend.workers.handlers import register

STAGE = "creative.daily.episode"
ACTOR = "policy:daily"
ERROR = {JobState.FAILED, JobState.DEAD_LETTER, JobState.CANCELLED}
jobs = Job.__table__


def _query(account, entry=None):
    q = select(jobs).where(jobs.c.account_id == account, jobs.c.stage == STAGE)
    return q.where(jobs.c.payload["entry_id"].as_string() == entry) if entry else q


def project_context(engine, slug, entry_id):
    """Read the exact Creative Library input and output pins without using today's profile."""
    with engine.connect() as conn:
        account = daily._account(conn, slug)
        entry = daily._entry(conn, account, entry_id)
        pin = entry["brief"].get("story_workflow")
        job = conn.execute(_query(account, entry_id)).mappings().one_or_none()
        if not pin or not job:
            daily.fail("DAILY_WORKFLOW_NOT_FOUND", 404)
        p = job["payload"]
        if (p.get("account") != account or p.get("slug") != slug
                or p.get("brief", {}).get("story_workflow") != pin):
            daily.fail("DAILY_WORKFLOW_CORRUPT")
        spec = story_workflow.verify_job(conn, p)
        daily._check_product(conn, slug, p["policy"])
        packet = daily.production_packet(engine, slug, entry_id, connection=conn)
        frozen = daily._plan(conn, account, entry["plan_id"], entry["plan_version"])
        doc = frozen["document"]
        actor = doc["character"]
        generated = bool(entry["brief"].get("frozen_episode"))
        key = str(uuid5(NAMESPACE_URL, job["id"])) if generated else p["template_id"]
        if (packet["plan_id"] != key or
                (generated and (packet["plan_version"] != 1 or
                 packet["plan_sha256"] != (job["result"] or {}).get("plan_sha256"))) or
                (not generated and packet["plan_sha256"] != p["template_sha256"]) or
                entry["profile_version"] != spec["profile_version"] or
                p["brief"]["topic"] != entry["brief"]["topic"] or
                p["brief"]["topic"] not in spec["topics"] or
                daily._owned(entry["brief"]) != daily._owned(p["policy"]) or
                spec["actor"] != {"id": actor["id"], "version": actor["version"],
                                  "sha256": hash_payload(actor["payload"])}):
            daily.fail("DAILY_WORKFLOW_CORRUPT")
        _, directed, _, _ = reference_cut._context(conn, slug, packet)
        shots = []
        fields = ("scene", "action", "dialogue", "camera", "light", "style", "recipe")
        for raw, source, compiled in zip(doc["plan"]["shots"], directed, packet["shots"], strict=True):
            if (any(raw[k] != compiled[k] for k in fields) or
                    any(source[k] != compiled[k] for k in ("number", "start_s", "end_s"))):
                daily.fail("DAILY_WORKFLOW_CORRUPT")
            shot = {k: compiled[k] for k in (*fields, "number", "start_s", "end_s", "references")}
            shots.append({**shot, "scene_id": source["scene_id"]})
        # Deliberately omit credentials, raw rights evidence, job payloads, and other slot topics.
        body = {
            "schema": "factory.story-context.v1", "account_slug": slug, "entry_id": entry_id,
            "workflow": pin, "profile_version": spec["profile_version"], "input_plan": spec["plan"],
            "stage": "FROZEN_EPISODE" if generated else "TEMPLATE",
            "plan": {"id": packet["plan_id"], "version": packet["plan_version"], "sha256": packet["plan_sha256"]},
            "packet_sha256": packet["packet_sha256"], "topic": p["brief"]["topic"],
            "cast": packet["cast"], "voice": spec["voice"], "language": packet["language"],
            "ratio": packet["ratio"], "cards": {k: daily._card_pin(v) for k, v in doc["cards"].items()},
            "shots": shots, "video": spec["video"], "continuity": spec["continuity"],
            "product": {"sha256": spec["product_sha256"], "use": "TIMED_PNG_OVERLAY",
                        "rights": "OWN", "start_s": spec["banner"]["start_s"], "end_s": spec["banner"]["end_s"]},
            "policy_sha256": spec["policy_sha256"], "publication_authorized": False,
            "external_transfer_authorized": False,
        }
        return {**body, "context_sha256": hash_payload(body)}


def enqueue_in_profile(conn, account, slug, row, profile, *, studio_cycle=None):
    existing = conn.execute(_query(account, row["id"])).mappings().one_or_none()
    if existing:
        return existing["id"]
    if row["run_id"] or row["job_id"]:
        daily.fail("EPISODE_ENTRY_IN_USE")
    daily._check_product(conn, slug, profile["automation"])
    payload = {"account": account, "slug": slug, "entry_id": row["id"], "profile_version": profile["version"],
               "template_id": row["plan_id"], "template_version": row["plan_version"],
               "template_sha256": row["plan_sha256"], "brief": row["brief"], "policy": profile["automation"]}
    if studio_cycle:
        payload["cycle_sha256"] = studio_cycle
        payload["studio_grant"] = {"rights_confirmed": True, "audio_intent": "AUDIBLE",
                                   "external_cost_micros": 0, "scope": "LOCAL_REVIEW"}
    return enqueue_in(conn, JobSpec(STAGE, ResourceClass.CPU, payload, account_id=account,
        not_before=row["scheduled_at"] if studio_cycle and studio_episode.LOCAL_TIME in row["brief"] else None,
        idempotency_key=hash_payload([STAGE, account, row["id"]]))).job_id


def start(engine, slug, day, version, workflow_sha256=None):
    with write_transaction(engine) as conn:
        account = daily._account(conn, slug)
        profile = daily._profile(conn, account)
        if not profile or profile["version"] != version:
            daily.fail("DAILY_STALE_PROFILE")
        if not profile["automation"]:
            daily.fail("EPISODE_POLICY_REQUIRED", 422)
        row = daily._new_entry(conn, account, profile, day, daily._timezone(conn, slug))
        pin = row["brief"].get("story_workflow")
        if workflow_sha256 and (not pin or pin["sha256"] != workflow_sha256):
            daily.fail("DAILY_WORKFLOW_STALE")
        return {"job_id": enqueue_in_profile(conn, account, slug, row, profile)}


def _motion_offer(conn, settings, slug, packet):
    motion = daily_comfy.motion_plan(conn, slug, packet)
    if not motion:
        return None
    directions = daily_dialogue.directions(conn, settings, slug, packet)
    if len(directions) != 3 or not all(d["voice"] == "piper-denis-ru/1" for d in directions.values()):
        return None
    configured = (settings.gpu_enabled and settings.comfy_local_port is not None
                  and bool(settings.desktop_cycle_sha) and all(d["available"] for d in directions.values()))
    return dict(motion, available=configured, voice=next(iter(directions.values()))["voice"])


def motion_options(engine, settings, slug, entry, digest):
    with engine.connect() as conn:
        packet = daily.production_packet(engine, slug, entry, connection=conn)
        if packet["packet_sha256"] != digest:
            daily.fail("CUT_PACKET_STALE")
        offer = _motion_offer(conn, settings, slug, packet)
        if offer:
            account = daily._account(conn, slug)
            row = conn.execute(_query(account, entry)).mappings().one_or_none()
            if row and row["payload"].get("motion"):
                return dict(offer, job_id=row["id"])
            if not row and not _occupied(conn, account, entry):
                return offer
        return None


def _occupied(conn, account, entry):
    row = daily._entry(conn, account, entry)
    return row["run_id"] or row["job_id"] or conn.scalar(select(Job.id).where(
        Job.account_id == account, Job.payload["entry_id"].as_string() == entry,
        Job.stage.in_((comfy_wire.STAGE, daily_assembly.STAGE, daily_script.STAGE))))


def start_motion(engine, settings, slug, entry, body):
    """One explicit local run. Neither a standing policy nor permission to publish."""
    if body["confirmed"] is not True or body["rights_confirmed"] is not True or not body["evidence"].strip():
        daily.fail("WHOLE_RIGHTS_REQUIRED", 422)
    with write_transaction(engine) as conn:
        account = daily._account(conn, slug)
        packet = daily.production_packet(engine, slug, entry, connection=conn)
        offer = _motion_offer(conn, settings, slug, packet)
        if (not offer or packet["packet_sha256"] != body["packet_sha256"]
                or any(offer[k] != body[k] for k in ("prop_sha256", "recipe"))):
            daily.fail("CUT_PACKET_STALE")
        policy = {"wan_profile": daily_comfy.DETAIL, "rights": "OWN", "evidence": body["evidence"],
                  "captions": True, "speech_recipe": speech.piper_speech.STABLE_LINE}
        motion = {k: offer[k] for k in ("prop_sha256", "recipe", "moves")}
        payload = {"account": account, "slug": slug, "entry_id": entry, "packet_sha256": packet["packet_sha256"],
                   "template_sha256": packet["plan_sha256"], "motion": motion, "policy": policy}
        previous = conn.execute(_query(account, entry)).mappings().one_or_none()
        if previous and previous["payload"] == payload:
            return {"job_id": previous["id"]}
        if previous or _occupied(conn, account, entry):
            daily.fail("EPISODE_ENTRY_IN_USE")
        if not offer["available"]:
            daily.fail("COMFY_NOT_CONFIGURED", 422)
        job = enqueue_in(conn, JobSpec(STAGE, ResourceClass.CPU, payload, account_id=account,
                                       idempotency_key=hash_payload([STAGE, account, entry])))
        return {"job_id": job.job_id}


def start_approved(engine, slug, entry_id, body):
    if body["rights_confirmed"] is not True:
        daily.fail("WHOLE_RIGHTS_REQUIRED", 422)
    if body.get("previous_job_id"):
        daily.fail("EPISODE_APPROVED_RETRY_MANUAL", 422)
    with write_transaction(engine) as conn:
        account = daily._account(conn, slug)
        row = daily._entry(conn, account, entry_id)
        packet = daily.production_packet(engine, slug, entry_id, connection=conn)
        existing = conn.execute(_query(account, entry_id)).mappings().one_or_none()
        if (existing and not existing["payload"].get("approved_assembly_job")) or (row["run_id"] and not existing):
            daily.fail("EPISODE_ENTRY_IN_USE")
        assembly = daily_assembly.request_in(conn, packet, body, approved=True)
        assembly_id = assembly["job_id"]
        if existing:
            if existing["payload"]["approved_assembly_job"] != assembly_id:
                daily.fail("EPISODE_APPROVED_ASSEMBLY_CHANGED")
            return {"job_id": existing["id"], "assembly_job_id": assembly_id}
        payload = {"account": account, "slug": slug, "entry_id": entry_id, "template_sha256": packet["plan_sha256"],
                   "approved_assembly_job": assembly_id}
        job = enqueue_in(conn, JobSpec(STAGE, ResourceClass.CPU, payload, account_id=account,
                                       idempotency_key=hash_payload([STAGE, account, entry_id])))
        return {"job_id": job.job_id, "assembly_job_id": assembly_id}


def status(engine, slug):
    with engine.connect() as conn:
        account = daily._account(conn, slug, active=False)
        rows = conn.execute(_query(account).order_by(jobs.c.created_at.desc(), jobs.c.id.desc()).limit(30)).mappings().all()
        scenes = {job for row in rows for job in (row["result"] or {}).get("scenes", {}).values()}
        states = dict(conn.execute(select(jobs.c.id, jobs.c.state).where(jobs.c.account_id == account,
            jobs.c.stage == comfy_wire.STAGE, jobs.c.id.in_(scenes))).all()) if scenes else {}
        return {"episodes": [_view(row, states) for row in rows]}


def _preflight(ctx, packet):
    p = ctx.payload
    with ctx.engine.connect() as conn:
        _, shots, _, _ = reference_cut._context(conn, p["slug"], packet)
        document = daily._plan(conn, p["account"], packet["plan_id"], packet["plan_version"])["document"]
        if (packet["language"] != "ru" or packet["ratio"] != "9:16" or len(shots) != 3
                or any(s["end_s"] - s["start_s"] != 5 or s["operation"] != "direct" or (s["references"] and not p.get("motion"))
                       for s in shots)
                or not document["character"] or document.get("second_character")):
            daily.fail("EPISODE_UNSUPPORTED_TEMPLATE")
        voice = document["character"]["payload"].get("avatar_voice")
        if not voice or not voice.startswith("piper-") or voice not in speech.configured_profiles(ctx.settings):
            daily.fail("EPISODE_PINNED_PIPER_REQUIRED")
        banner = p["policy"].get("partner_banner")
        if banner:
            reference_cut._banner(conn, p["slug"], banner, with_bytes=True)
    if p["policy"].get("continuity") == daily_script.local_script.SMOOTH:
        tools = ffmpeg.locate(ctx.settings.ffmpeg_candidates())
        if not tools or not {"minterpolate", "tpad"} <= ffmpeg.list_names(tools, "-filters"):
            daily.fail("EPISODE_INTERPOLATION_UNAVAILABLE")
    daily_assembly._space(ctx.settings, ctx.temp_dir)
    daily_assembly._space(ctx.settings, ctx.settings.db_path.parent)


def _view(row, states):
    progress = row["result"] or {}
    reason = re.fullmatch(r"(?:[A-Za-z]+: )?((?:EPISODE|DAILY|SCRIPT|AVATAR|CUT|COMFY|WHOLE)_[A-Z0-9_]+)",
                          row["last_error"] or "")
    checks = {scene: states.get(job) for scene, job in progress.get("scenes", {}).items()}
    sequence = row["payload"].get("policy", {}).get("continuity")
    return {**({"continuity": sequence, "topic": row["payload"]["brief"]["topic"]} if sequence else {}),
            "job_id": row["id"], "entry_id": row["payload"]["entry_id"], "state": row["state"], "scenes": checks,
            "progress": {k: progress[k] for k in ("phase", "review", "master") if k in progress},
            "reason": reason[1] if reason else "EPISODE_FAILED" if row["state"] in ERROR else None}


def _fence(ctx, conn):
    ctx.check_cancelled()
    daily._fenced(conn, ctx.lease)
    p = ctx.payload
    if daily._account(conn, p["slug"]) != p["account"]:
        daily.fail("EPISODE_ACCOUNT_CHANGED")
    if p.get("approved_assembly_job") or p.get("motion"):
        return
    if studio_episode.PIN in p["brief"] or "studio_grant" in p:
        studio_episode.fence(conn, ctx)
        if not p["profile_version"]:
            return
    story_workflow.verify_job(conn, p)
    profile = daily._profile(conn, p["account"])
    if not profile or not profile["enabled"]:
        raise ResourceUnavailable("EPISODE_PROFILE_PAUSED", retry_after_s=15)
    if profile["automation"] != p["policy"]:
        daily.fail("EPISODE_POLICY_CHANGED")
    if daily._owned(p["policy"]):
        if daily._owned(p["brief"]) != daily._owned(p["policy"]):
            daily.fail("EPISODE_PRODUCT_CHANGED")
        daily._check_product(conn, p["slug"], p["policy"])


def _save(ctx, state, *, fence=None):
    with write_transaction(ctx.engine) as conn:
        (fence or partial(_fence, ctx))(conn)
        conn.execute(jobs.update().where(jobs.c.id == ctx.lease.job_id).values(result=state))


def _child(ctx, job_id, stage, label):
    with ctx.engine.connect() as conn:
        row = conn.execute(select(jobs).where(jobs.c.id == job_id, jobs.c.account_id == ctx.payload["account"],
                                             jobs.c.stage == stage)).mappings().one_or_none()
    if not row or row["payload"]["entry_id"] != ctx.payload["entry_id"]:
        daily.fail("EPISODE_CHILD_CHANGED")
    if row["state"] in ERROR:
        daily.fail("EPISODE_" + label + "_" + row["state"])
    return row["result"] if row["state"] == JobState.COMPLETED else None


def _distinct_story(shots, prior):
    """Reject recycled beats, including shuffled scenes and intro-only rewrites."""
    for field in ("dialogue", "action", "scene"):
        previous = [daily._normalized(s[field]) for s in prior]
        current = [daily._normalized(s[field]) for s in shots]
        if not all(current) or (field != "scene" and len(set(current)) < 2):
            return False
        novel = sum(not any(SequenceMatcher(None, value, old, autojunk=False).ratio() >= 0.85
                            for old in previous) for value in current)
        if novel < 2:
            return False
    return True


def _freeze(ctx, state, packet, proposal):
    p = ctx.payload
    local = daily_script.local_script
    shots = local.validate_shots({"shots": proposal["shots"]})
    local.validate_variation(packet, shots)
    with write_transaction(ctx.engine) as conn:
        _fence(ctx, conn)
        row = daily._entry(conn, p["account"], p["entry_id"])
        if row["plan_sha256"] != p["template_sha256"] or row["run_id"] or row["job_id"]:
            daily.fail("EPISODE_ENTRY_IN_USE")
        # Manual downstream tasks may already have pinned the template. Do not silently move them.
        started = conn.scalar(select(jobs.c.id).where(jobs.c.account_id == p["account"],
            jobs.c.stage.in_((comfy_wire.STAGE, daily_assembly.STAGE)),
            jobs.c.payload["entry_id"].as_string() == p["entry_id"]).limit(1))
        if started:
            daily.fail("EPISODE_ENTRY_IN_USE")
        other = daily._entry_for_day(conn, p["account"], row["day"], 3 - row["slot"])
        if other and other["brief"].get("frozen_episode"):
            # Compare actual spoken text, not a proposal hash containing job-specific IDs.
            spoken = daily._normalized(" ".join(shot["dialogue"] for shot in shots))
            previous = daily._normalized(" ".join(shot["dialogue"] for shot in other["brief"]["shots"]))
            if spoken and spoken == previous:
                daily.fail("EPISODE_SCRIPT_REPEATED")
            if daily._owned(row["brief"]) and not _distinct_story(shots, other["brief"]["shots"]):
                daily.fail("EPISODE_STORY_REUSED")
        template = daily._plan(conn, p["account"], p["template_id"], p["template_version"])
        plan = dict(template["document"]["plan"])
        if p["policy"].get("continuity"):
            if (proposal.get("continuity") != local.LINKED or proposal.get("topic") != p["brief"]["topic"]
                    or proposal["proposal_sha256"] != hash_payload({k: v for k, v in proposal.items() if k != "proposal_sha256"})):
                daily.fail("SCRIPT_RESULT_CHANGED")
            seed = p["policy"].get("writer_seed")
            if seed is not None and proposal["provenance"]["seed"] != seed:
                daily.fail("SCRIPT_RESULT_CHANGED")
            local.validate_visual(proposal.get("visual"))
        plan["goal"] = p["brief"]["topic"][:100]
        plan["name"] = ("Daily " + row["day"] + " · " + p["brief"]["topic"])[:100]
        plan["shots"] = [{**original, **generated} for original, generated in zip(plan["shots"], shots, strict=True)]
        with Session(conn) as session:
            frozen = compile_checked(session, p["account"], p["slug"], Plan.model_validate(plan))
        key = str(uuid5(NAMESPACE_URL, ctx.lease.job_id))
        blob = CreativeVersion.__table__
        conn.execute(blob.insert().values(account_id=p["account"], kind="plan", document_id=key, version=1,
                                          payload=frozen, digest=hash_payload(frozen)))
        brief = daily.make_brief(p["account"], date.fromisoformat(row["day"]), frozen, [p["brief"]["topic"]],
                                 p["brief"]["timezone"])
        if studio_episode.PIN in row["brief"]:
            brief[studio_episode.PIN] = row["brief"][studio_episode.PIN]
            if studio_episode.LOCAL_TIME in row["brief"]:
                brief[studio_episode.LOCAL_TIME] = row["brief"][studio_episode.LOCAL_TIME]
            brief["frozen_episode"] = True
        if row["brief"].get("monetization"):
            brief["monetization"] = row["brief"]["monetization"]
            brief["frozen_episode"] = True
            if "story_workflow" in row["brief"]:
                brief["story_workflow"] = row["brief"]["story_workflow"]
        conn.execute(daily.entries.update().where(daily.entries.c.id == row["id"]).values(
            brief=brief, plan_id=key, plan_version=1, plan_sha256=frozen["sha256"]))
        state.update(plan_id=key, plan_sha256=frozen["sha256"], script_sha256=proposal["proposal_sha256"], phase="SCENES")
        conn.execute(jobs.update().where(jobs.c.id == ctx.lease.job_id).values(result=state))


def _linked_speech(continuity):
    tts = speech.piper_speech
    return {
        daily_script.local_script.LINKED: tts.STABLE_LINE,
        daily_script.local_script.STABLE: tts.CLEAR_LINE,
        daily_script.local_script.NATURAL: tts.ARTICULATE_LINE,
        daily_script.local_script.SMOOTH: tts.ARTICULATE_LINE,
    }[continuity]


def _line(ctx, packet, scene):
    p = ctx.payload
    with ctx.engine.connect() as conn:
        direction = daily_dialogue.directions(conn, ctx.settings, p["slug"], packet).get(scene)
    if not direction or not direction["available"] or not direction["voice"].startswith("piper-"):
        daily.fail("EPISODE_PINNED_PIPER_REQUIRED")
    try:
        recipe = p["policy"].get("speech_recipe") if p.get("motion") else None
        if p["policy"].get("continuity") and direction["voice"] == "piper-denis-ru/1":
            recipe = _linked_speech(p["policy"]["continuity"])
        args = (ctx.settings, direction["voice"], direction["text"], direction["seconds"])
        try:
            audio = speech.synthesize(*args, **({"recipe": recipe} if recipe else {}))
        except speech.LineOverrun:
            allow_normal = p["policy"].get("continuity") == daily_script.local_script.SMOOTH or "studio_grant" in p
            if not allow_normal or recipe != speech.piper_speech.ARTICULATE_LINE:
                raise
            ctx.check_cancelled()
            recipe = speech.piper_speech.NORMAL_PACE
            try:
                audio = speech.synthesize(*args, recipe=recipe)
            except speech.LineOverrun:
                daily.fail("EPISODE_DIALOGUE_TOO_LONG", 422)
        direction["recipe"] = recipe
    except avatar.AvatarError as exc:
        daily.fail(exc.code, exc.status)
    return direction, audio


def _record_lines(ctx, state, packet, shots, choices=None):
    """Checkpoint each verified WAV independently. No SQLite lock is held during Piper."""
    p = ctx.payload
    rights = p["policy"]["rights"]
    evidence = p["policy"]["evidence"]
    for shot in shots:
        ctx.check_cancelled()
        scene = shot["scene_id"]
        if scene in state["lines"]:
            continue
        direction, audio = _line(ctx, packet, scene)
        line = {"digest": sha256_hex(audio), "scene_id": scene, "push_in": False,
                "rights": rights, "evidence": evidence, "caption": direction["text"] if p["policy"]["captions"] else ""}
        if choices is not None:
            line["visual_sha256"] = choices[scene]
        with write_transaction(ctx.engine) as conn:
            _fence(ctx, conn)
            blob = CreativeReference.__table__
            if not conn.scalar(select(blob.c.digest).where(blob.c.account_id == p["account"], blob.c.digest == line["digest"])):
                conn.execute(blob.insert().values(account_id=p["account"], digest=line["digest"],
                                                   data=audio, media_type="audio/wav"))
            if p["policy"].get("continuity") in daily_script.local_script.SEEDED_POLICIES:
                tts = speech.piper_speech
                recipe = direction["recipe"]
                state.setdefault("speech", {})[scene] = {
                    "voice": direction["voice"], "wav_sha256": line["digest"],
                    **({"recipe": recipe,
                        "input_sha256": sha256_hex(tts.project(direction["text"], recipe).encode("utf-8"))}
                       if direction["voice"] == "piper-denis-ru/1" else {}),
                }
            state["lines"][scene] = line
            conn.execute(jobs.update().where(jobs.c.id == ctx.lease.job_id).values(result=state))


def _check_recordings(ctx, state, packet, shots):
    """Do not silently regenerate or reassign a missing or altered line after restart."""
    p = ctx.payload
    expected = {shot["scene_id"] for shot in shots}
    if set(state["lines"]) != expected or set(state.get("speech", {})) != expected:
        daily.fail("EPISODE_DIALOGUE_CHANGED")
    with ctx.engine.connect() as conn:
        directions = daily_dialogue.directions(conn, ctx.settings, p["slug"], packet)
        for shot in shots:
            key = shot["scene_id"]
            direction = directions.get(key)
            line = state["lines"].get(key)
            stamp = state.get("speech", {}).get(key)
            if (not line or not stamp or not direction or line.get("scene_id") != key or line.get("push_in") is not False
                    or stamp.get("voice") != direction["voice"] or stamp.get("wav_sha256") != line["digest"]
                    or line["rights"] != p["policy"]["rights"] or line["evidence"] != p["policy"]["evidence"]
                    or line["caption"] != (direction["text"] if p["policy"]["captions"] else "")):
                daily.fail("EPISODE_DIALOGUE_CHANGED")
            if direction["voice"] == "piper-denis-ru/1":
                tts = speech.piper_speech
                recipe = stamp.get("recipe")
                if (recipe not in (tts.ARTICULATE_LINE, tts.NORMAL_PACE)
                        or stamp.get("input_sha256") != sha256_hex(tts.project(direction["text"], recipe).encode())):
                    daily.fail("EPISODE_DIALOGUE_CHANGED")
            _, audio = reference_cut._narration(conn, p["slug"], (line["digest"], line["rights"], line["evidence"]),
                                                 with_bytes=True)
            if audio["sample_count"] > audio["sample_rate"] * direction["seconds"]:
                daily.fail("EPISODE_DIALOGUE_TOO_LONG", 422)


def _prepare_assembly(ctx, state, packet, shots, choices, *, fence):
    p = ctx.payload
    smooth = p["policy"].get("continuity") == daily_script.local_script.SMOOTH
    if smooth:
        _check_recordings(ctx, state, packet, shots)
        for scene, line in state["lines"].items():
            line["visual_sha256"] = choices[scene]
    else:
        _record_lines(ctx, state, packet, shots, choices)
        if "studio_grant" in p:
            _check_recordings(ctx, state, packet, shots)
            if any(line.get("visual_sha256") != choices[key] for key, line in state["lines"].items()):
                daily.fail("EPISODE_SCENE_CHANGED")
    body = {"confirmed": True, "packet_sha256": packet["packet_sha256"],
            "choices": [choices[s["scene_id"]] for s in shots], "narration": None,
            "lines": list(state["lines"].values()), "partner_banner": p["policy"].get("partner_banner")}
    if smooth:
        body["cadence"] = reference_cut.SMOOTH_CADENCE
    return daily_assembly.enqueue(ctx.engine, p["slug"], p["entry_id"], body, fence=fence)["job_id"]


@register(STAGE)
def run(ctx):
    p = ctx.payload
    settings = ctx.settings
    slug, entry = p["slug"], p["entry_id"]
    fence = partial(_fence, ctx)
    approved = p.get("approved_assembly_job")
    with ctx.engine.connect() as conn:
        _fence(ctx, conn)
        state = conn.scalar(select(jobs.c.result).where(jobs.c.id == ctx.lease.job_id))
        packet = daily.production_packet(ctx.engine, slug, entry, connection=conn)
    if state and state["phase"] == "READY":
        return state
    policy = p.get("policy", {})
    linked = policy.get("continuity") in daily_script.local_script.LINKED_POLICIES
    if ((policy.get("continuity") and not linked)
            or ("writer_seed" in policy and policy.get("continuity") not in daily_script.local_script.SEEDED_POLICIES)):
        daily.fail("EPISODE_CHILD_CHANGED")
    if linked and not settings.desktop_cycle_sha:
        raise ResourceUnavailable("EPISODE_LOCAL_GPU_REQUIRED", retry_after_s=30)
    if not approved and (not settings.gpu_enabled or settings.comfy_local_port is None):
        raise ResourceUnavailable("EPISODE_LOCAL_GPU_REQUIRED", retry_after_s=30)
    initial = state is None
    state = state or ({"phase": "ASSEMBLY", "assembly_job": approved} if approved else
                      {"phase": "SCRIPT", "scenes": {}, "lines": {}})
    if packet["plan_sha256"] != state.get("plan_sha256", p["template_sha256"]):
        daily.fail("EPISODE_PLAN_CHANGED")
    if approved:
        if initial:
            _save(ctx, state)
        return _finish(ctx, state, fence)
    if p.get("motion"):
        with ctx.engine.connect() as conn:
            if (packet["packet_sha256"] != p["packet_sha256"]
                    or daily_comfy.motion_plan(conn, slug, packet) != p["motion"]):
                daily.fail("CUT_PACKET_STALE")
        if not settings.desktop_cycle_sha:
            raise ResourceUnavailable("EPISODE_LOCAL_GPU_REQUIRED", retry_after_s=30)
        if initial:
            _preflight(ctx, packet)
            state.update(plan_id=packet["plan_id"], plan_sha256=packet["plan_sha256"], phase="SCENES")
            _save(ctx, state)
    if not state.get("plan_id"):
        if "script_job" not in state:
            _preflight(ctx, packet)
            if initial and studio_episode.LOCAL_TIME in p["brief"]:
                # Persist admission under the lease before Qwen can be enqueued.
                _save(ctx, state)
            body = SimpleNamespace(packet_sha256=packet["packet_sha256"], previous_job_id=None)
            state["script_job"] = daily_script.enqueue(ctx.engine, slug, entry, body, gpu_enabled=True,
                                                       fence=fence, linked=linked,
                                                       writer_seed=policy.get("writer_seed"))["job_id"]
            _save(ctx, state)
        proposal = _child(ctx, state["script_job"], daily_script.STAGE, "SCRIPT")
        if proposal is None:
            raise ResourceUnavailable("EPISODE_WAITING_SCRIPT", retry_after_s=3)
        daily_script.validate_import(ctx.engine, slug, entry, proposal)
        _freeze(ctx, state, packet, proposal)
        packet = daily.production_packet(ctx.engine, slug, entry)
    with ctx.engine.connect() as conn:
        _, shots, _, _ = reference_cut._context(conn, slug, packet)
    smooth = policy.get("continuity") == daily_script.local_script.SMOOTH
    if smooth and not state["scenes"]:
        state["phase"] = "DIALOGUE"
        _save(ctx, state)
        _record_lines(ctx, state, packet, shots)
    if len(state["scenes"]) < len(shots):
        for shot in shots:
            scene = shot["scene_id"]
            if scene in state["scenes"]:
                continue
            if linked and shot["number"] > 1:
                prior = shots[shot["number"] - 2]["scene_id"]
                if not _child(ctx, state["scenes"][prior], comfy_wire.STAGE, "SCENE"):
                    raise ResourceUnavailable("EPISODE_WAITING_SCENES", retry_after_s=4)
            ctx.check_cancelled()
            if smooth:
                _check_recordings(ctx, state, packet, shots)
                if state["phase"] == "DIALOGUE":
                    state["phase"] = "SCENES"
                    _save(ctx, state)
            body = {"packet_sha256": packet["packet_sha256"], "scene_id": scene, "confirmed": True,
                    "profile": p["policy"].get("wan_profile", daily_comfy.PROFILE),
                    "rights": p["policy"]["rights"], "evidence": p["policy"]["evidence"]}
            if p.get("motion"):
                body["prop_sha256"] = p["motion"]["prop_sha256"]
            state["scenes"][scene] = daily_comfy.enqueue(
                ctx.engine, settings, slug, entry, body, fence=fence, motion=p.get("motion"),
                **({"sequence_id": ctx.lease.job_id} if linked else {}))["job_id"]
            _save(ctx, state)
    choices = {}
    for scene, job in state["scenes"].items():
        take = _child(ctx, job, comfy_wire.STAGE, "SCENE")
        if take:
            if take["scene_id"] != scene:
                daily.fail("EPISODE_SCENE_CHANGED")
            choices[scene] = take["digest"]
    if len(choices) != len(shots):
        raise ResourceUnavailable("EPISODE_WAITING_SCENES", retry_after_s=3)
    if "assembly_job" not in state:
        if not smooth:
            state["phase"] = "DIALOGUE"
            _save(ctx, state)
        state["assembly_job"] = _prepare_assembly(ctx, state, packet, shots, choices, fence=fence)
        state["phase"] = "ASSEMBLY"
        _save(ctx, state)
    return _finish(ctx, state, fence)


@register(studio_graph.STAGE)
def finish_graph(ctx):
    """Continue an explicitly confirmed saved graph using Daily's normal Review steps."""
    p = ctx.payload

    def fence(conn):
        ctx.check_cancelled()
        daily._fenced(conn, ctx.lease)
        if daily._account(conn, p["slug"]) != p["account"]:
            daily.fail("EPISODE_ACCOUNT_CHANGED")
        studio_graph.check_job(conn, ctx)

    with ctx.engine.connect() as conn:
        fence(conn)
        prior = conn.scalar(select(jobs.c.result).where(jobs.c.id == ctx.lease.job_id))
    # Never accept a cached item as authority. Recover by the exact assembly job,
    # even if the process died after handoff but before the progress write.
    state = {"phase": "ASSEMBLY", "assembly_job": p["assembly_job"]}
    return _finish(ctx, state, fence, audio_intent=p["audio_intent"], actor="policy:studio-graph-v1", prior=prior)


def _finish(ctx, state, fence, *, audio_intent="AUDIBLE", actor=ACTOR, prior=None):
    p = ctx.payload
    slug, entry = p["slug"], p["entry_id"]
    receipt = _child(ctx, state["assembly_job"], daily_assembly.STAGE, "ASSEMBLY")
    if receipt is None:
        raise ResourceUnavailable("EPISODE_WAITING_ASSEMBLY", retry_after_s=3)
    if "review" not in state:
        ctx.check_cancelled()
        state["review"] = whole_review.handoff(ctx.engine, ctx.settings, slug, entry, state["assembly_job"],
                                             receipt["sha256"], audio_intent, rights_confirmed=True, actor=actor,
                                             fence=fence)
        if prior and (prior.get("assembly_job") != state["assembly_job"] or prior.get("review") != state["review"]):
            daily.fail("CUT_GRAPH_REVIEW_CHANGED")
        state["phase"] = "MASTER"
        if not prior:
            _save(ctx, state, fence=fence)
    ref = state["review"]
    ctx.check_cancelled()
    tools = ffmpeg.locate(ctx.settings.ffmpeg_candidates())
    paths = MediaPaths(ctx.settings.media_dir)
    result = review.request_render(ctx.engine, paths, p["account"], ref["item_id"], edit_version_id=ref["edit_version_id"],
                                   tools=tools, actor=actor, fence=fence)
    render = result["approval_render"]
    if render["state"] in ("FAILED", "CANCELLED", "DEAD_LETTER", "UNAVAILABLE"):
        daily.fail("EPISODE_MASTER_FAILED")
    if render["state"] != "READY":
        raise ResourceUnavailable("EPISODE_WAITING_MASTER", retry_after_s=3)
    if prior and prior.get("master") and prior["master"] != render["artifact_id"]:
        daily.fail("CUT_GRAPH_REVIEW_CHANGED")
    state.update(phase="READY", master=render["artifact_id"])
    _save(ctx, state, fence=fence)
    return state
