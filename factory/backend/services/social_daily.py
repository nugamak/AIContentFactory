"""Frozen daily briefs on the existing CPU queue, with an explicit handoff to Review."""
from contextlib import nullcontext
from datetime import date, timedelta
from unicodedata import normalize
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from factory.backend.api.routes.creative import consent_for
from factory.backend.core.ids import hash_payload, new_ulid, sha256_hex, utcnow
from factory.backend.creative.daily_preview import DailyPreviewProvider, TimingPreview
from factory.backend.creative.models import CreativeReference, CreativeVersion
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Account, Artifact, ContentItem, EditDocumentVersion, Job, PipelineRun
from factory.backend.jobs.control import kill_switch_engaged
from factory.backend.jobs.queue import JobSpec, LeaseLost, cancel_in, enqueue_in
from factory.backend.jobs.states import JobState, ResourceClass
from factory.backend.pipeline.artifacts import verify_complete
from factory.backend.pipeline.select import SelectionSnapshotInvalid, frozen_selection
from factory.backend.pipeline.storage import UnsafePath
from factory.backend.review.service import ReviewError, check_publication_master, confirm_publication_master
from factory.backend.services.config_service import resolve_for_account
from factory.backend.services.social_daily_tables import entries, profiles
from factory.backend.services.social_time import scheduled_utc
from factory.backend.workers.handlers import register

TICK = "s3.daily.plan"
PREVIEW = "s3.daily.preview"


def fail(code, status=409):
    raise ReviewError(code, code, status)


def _account(conn, slug, active=True):
    row = conn.execute(select(Account.id, Account.status).where(Account.slug == slug)).one_or_none()
    if row is None:
        fail("ACCOUNT_NOT_FOUND", 404)
    if active and row.status != "ACTIVE":
        fail("SOCIAL_ACCOUNT_INACTIVE")
    return row.id


def _timezone(conn, slug):
    with Session(conn) as session:
        return str(resolve_for_account(session, slug)[1].config.account.timezone)


def _profile(conn, account_id):
    return conn.execute(select(profiles).where(profiles.c.account_id == account_id)).mappings().one_or_none()


def _profile_dto(row):
    if row is None:
        return None
    keys = ("version", "plan_id", "plan_version", "local_time", "enabled", "topics", "timezone",
            "tick_job_id", "automation")
    if row["second_local_time"]:
        keys += ("second_local_time", "second_tick_job_id")
    return {k: row[k] for k in keys}


def _plan(conn, account, key, version):
    payload = conn.scalar(select(CreativeVersion.payload).where(
        CreativeVersion.account_id == account, CreativeVersion.kind == "plan",
        CreativeVersion.document_id == key, CreativeVersion.version == version))
    if not payload:
        fail("DAILY_PLAN_NOT_FOUND", 404)
    document = payload["document"]
    if document["duration_s"] != 15 or hash_payload(document) != payload["sha256"]:
        fail("DAILY_REQUIRES_FROZEN_15S_PLAN", 422)
    # Re-read current consent rather than trusting the historical planning receipt.
    with Session(conn) as session:
        for actor in (document["character"], document.get("second_character")):
            if actor:
                try:
                    consent_for(session, account, actor["payload"], actor["id"])
                except HTTPException as exc:
                    fail(exc.detail["code"], exc.status_code)
    return payload


def _normalized(text):
    return "".join(c for c in normalize("NFKC", text).casefold() if c.isalnum())


def _slot_time(profile, slot):
    if slot == 1:
        return profile["local_time"]
    if slot == 2 and profile["second_local_time"]:
        return profile["second_local_time"]
    fail("DAILY_SLOT_INVALID", 422)


def _next_tick(conn, account, profile, now, slot=1):
    local_time = _slot_time(profile, slot)
    first = now.astimezone(ZoneInfo(profile["timezone"])).date()
    for offset in range(4):
        day = first + timedelta(days=offset)
        try:
            instant = scheduled_utc(f"{day}T{local_time}", profile["timezone"])
        except ReviewError as exc:
            if exc.code == "SOCIAL_DST_TIME_AMBIGUOUS_OR_MISSING":
                continue
            raise
        if instant > now:
            payload = {"account_id": account, "day": str(day), "version": profile["version"]}
            if slot != 1:
                payload["slot"] = slot
            return enqueue_in(conn, JobSpec(TICK, ResourceClass.CPU, payload, account_id=account,
                                            not_before=instant)).job_id
    fail("DAILY_INVALID_SCHEDULE", 422)


def _owned(policy):
    product = (policy or {}).get("monetization") or {}
    return product if product.get("kind") == "OWN_PRODUCT" else None


def _check_product(conn, slug, policy):
    product = _owned(policy)
    if not product:
        return
    from factory.backend.creative import reference_cut

    # The only eligible SKU here is the exact original PNG itself. No store lookup or model-supplied link.
    cap = product.get("max_external_cost_usd_micros")
    if (type(cap) is not int or cap != 0 or policy.get("continuity") != "wan-linked/4"
            or policy.get("wan_profile") != "wan-gguf-288x512/1"
            or product.get("program") != "OWN_ARTWORK" or product.get("mode") != "LOCAL_REHEARSAL"):
        fail("DAILY_PRODUCT_BUDGET", 422)
    grant = policy.get("partner_banner") or {}
    if (policy.get("rights") != "OWN" or not (policy.get("evidence") or "").strip()
            or grant.get("rights") != "OWN" or not product.get("product_sha256")
            or grant.get("digest") != product["product_sha256"]):
        fail("DAILY_PRODUCT_GRANT", 422)
    reference_cut._banner(conn, slug, grant, with_bytes=True)


def configure(engine, slug, body):
    with write_transaction(engine) as conn:
        account = _account(conn, slug)
        timezone = _timezone(conn, slug)
        old = _profile(conn, account)
        attrs = {k: body[k] for k in ("plan_id", "plan_version", "local_time", "enabled")}
        attrs["topics"] = body.get("topics", [])
        attrs["automation"] = body.get("automation")
        attrs["timezone"] = timezone
        second = body.get("second_local_time", old["second_local_time"] if old else None)
        attrs["second_local_time"] = second
        pilot = (attrs["automation"] or {}).get("monetization")
        if bool(second) != bool(pilot):
            fail("DAILY_REHEARSAL_SLOTS_REQUIRED", 422)
        if second:
            topics = [_normalized(topic) for topic in attrs["topics"]]
            # Slot keys are durable account-local identities. Changing their clock order never renumbers them.
            owned = _owned(attrs["automation"])
            if owned and attrs["enabled"]:
                _check_product(conn, slug, attrs["automation"])
            if (second == attrs["local_time"] or (not owned and second < attrs["local_time"])
                    or len(topics) < 2 or not all(topics)
                    or len(set(topics)) != len(topics)
                    or any("://" in topic or "www." in topic.casefold() for topic in attrs["topics"])
                    or attrs["automation"].get("continuity") != "wan-linked/4"):
                fail("DAILY_SECOND_SLOT_INVALID", 422)
        version = old["version"] if old else 0
        same = old and all(old[k] == v for k, v in attrs.items())
        if same and body["expected_version"] in (version - 1, version):
            ids = [old["tick_job_id"]] + ([old["second_tick_job_id"]] if second else [])
            states = list(conn.scalars(select(Job.state).where(Job.id.in_(ids)))) if old["enabled"] else []
            stopped = old["enabled"] and (len(states) != len(ids) or any(
                state in (JobState.CANCELLED, JobState.FAILED, JobState.DEAD_LETTER) for state in states))
            if not stopped or body["expected_version"] != version:
                return _profile_dto(old)
        if version != body["expected_version"]:
            fail("DAILY_STALE_PROFILE")
        if attrs["enabled"] or not old or (attrs["plan_id"], attrs["plan_version"]) != (old["plan_id"], old["plan_version"]):
            _plan(conn, account, attrs["plan_id"], attrs["plan_version"])
        for key in ("tick_job_id", "second_tick_job_id"):
            if old and old[key]:
                cancel_in(conn, old[key], reason="Daily profile changed")
        attrs["version"] = version + 1
        now = utcnow()
        attrs["tick_job_id"] = _next_tick(conn, account, attrs, now) if attrs["enabled"] else None
        attrs["second_tick_job_id"] = _next_tick(conn, account, attrs, now, 2) if second and attrs["enabled"] else None
        if old:
            conn.execute(profiles.update().where(profiles.c.account_id == account).values(**attrs))
        else:
            conn.execute(profiles.insert().values(account_id=account, **attrs))
        return _profile_dto(_profile(conn, account))


def _entry(conn, account, key):
    row = conn.execute(select(entries).where(entries.c.id == key, entries.c.account_id == account)).mappings().one_or_none()
    if not row:
        fail("DAILY_ENTRY_NOT_FOUND", 404)
    return row


def _card_pin(source):
    pin = {"version": source["version"], "sha256": source["sha256"]}
    name = source.get("snapshot", {}).get("name")
    if name:
        pin["name"] = name
    return pin


def _new_entry(conn, account, profile, day, timezone, slot=1):
    if not profile["enabled"]:
        fail("DAILY_PROFILE_PAUSED")
    if timezone != profile["timezone"]:
        fail("SOCIAL_ACCOUNT_TIMEZONE_CHANGED")
    instant = scheduled_utc(f"{day}T{_slot_time(profile, slot)}", timezone)
    existing = _entry_for_day(conn, account, day, slot)
    if existing:
        if existing["profile_version"] != profile["version"]:
            fail("DAILY_DAY_ALREADY_PINNED")
        return existing
    frozen = _plan(conn, account, profile["plan_id"], profile["plan_version"])
    topics = profile["topics"]
    if profile["second_local_time"]:
        topics = [topics[((day.toordinal() - 1) * 2 + slot - 1) % len(topics)]]
    brief = make_brief(account, day, frozen, topics, timezone)
    if profile["second_local_time"]:
        from factory.backend.services import story_workflow

        brief["monetization"] = profile["automation"]["monetization"]
        pin = story_workflow.binding(conn, account, profile, frozen)
        if pin:
            brief["story_workflow"] = pin
    other = _entry_for_day(conn, account, day, 3 - slot)
    if other and (_owned(brief) or _owned(other["brief"])) and _owned(brief) != _owned(other["brief"]):
        fail("DAILY_PRODUCT_CHANGED_TODAY")
    if other and _normalized(other["brief"]["topic"]) == _normalized(brief["topic"]):
        fail("DAILY_SLOT_TOPIC_USED")
    return _store_entry(conn, account, day, profile["version"], profile["plan_id"],
                        profile["plan_version"], frozen["sha256"], instant, brief, slot)


def _entry_for_day(conn, account, day, slot=1):
    return conn.execute(select(entries).where(
        entries.c.account_id == account, entries.c.day == str(day), entries.c.slot == slot)).mappings().one_or_none()


def _store_entry(conn, account, day, profile_version, plan_id, plan_version, digest, instant, brief, slot=1):
    key = new_ulid()
    conn.execute(entries.insert().values(id=key, account_id=account, day=str(day), slot=slot, profile_version=profile_version,
        plan_id=plan_id, plan_version=plan_version, plan_sha256=digest,
        scheduled_at=instant, brief=brief))
    return _entry(conn, account, key)


def make_brief(account, day, frozen, configured_topics, timezone):
    doc = frozen["document"]
    cast = [a for a in (doc["character"], doc.get("second_character")) if a]
    script = []
    for raw, shot in zip(doc["plan"]["shots"], doc["shots"], strict=True):
        script.append({k: raw[k] for k in ("scene", "action", "camera", "light", "style", "recipe", "dialogue")} |
                      {k: shot[k] for k in ("start_s", "end_s")})
    angles = {
        "en": ("Show one practical example.", "Compare two outcomes.", "Demonstrate the first step."),
        "ru": ("Покажите один практический пример.", "Сравните два результата.", "Покажите первый шаг."),
    }[doc["plan"]["language"]]
    topics = configured_topics or [doc["plan"]["goal"]]
    slot = day.toordinal()
    topic = topics[slot % len(topics)]
    angle = angles[(slot // len(topics)) % len(angles)]
    return {"key": hash_payload([account, str(day), frozen["sha256"], topic, angle]), "name": doc["plan"]["name"],
             "scenario": f"{topic} — {angle}", "topic": topic, "goal": doc["plan"]["goal"], "shots": script, "duration_s": 15,
             "language": doc["plan"]["language"], "timezone": timezone, "mode": "MOCK_TIMING",
             "cast": [{k: actor[k] for k in ("id", "version", "sha256")} |
                      {"name": actor["payload"]["name"]} for actor in cast],
             "cards": {k: _card_pin(v) for k, v in doc["cards"].items()}}


def _fenced(conn, lease):
    row = conn.execute(select(Job.state, Job.lease_token, Job.lease_expires_at).where(Job.id == lease.job_id)).one()
    if row.state != JobState.RUNNING or row.lease_token != lease.token or row.lease_expires_at <= utcnow():
        raise LeaseLost("The daily planning lease has expired")
    if kill_switch_engaged(conn):
        fail("SOCIAL_FACTORY_STOPPED")


@register(TICK)
def tick(ctx):
    ctx.check_cancelled()
    payload = ctx.lease.payload
    account = payload["account_id"]
    with write_transaction(ctx.engine) as conn:
        _fenced(conn, ctx.lease)
        profile = _profile(conn, account)
        slot = payload.get("slot", 1)
        key = "tick_job_id" if slot == 1 else "second_tick_job_id"
        if (slot not in (1, 2) or not profile or not profile["enabled"]
                or profile[key] != ctx.lease.job_id or profile["version"] != payload["version"]):
            return {"outcome": "PROFILE_CHANGED"}
        active_slug = conn.scalar(select(Account.slug).where(Account.id == account, Account.status == "ACTIVE"))
        # After downtime materialize only the scheduled occurrence, then resume in the future.
        try:
            if active_slug is None:
                fail("SOCIAL_ACCOUNT_INACTIVE")
            day = date.fromisoformat(payload["day"])
            if profile["second_local_time"]:
                zone = profile["timezone"]
                due = scheduled_utc(f"{day}T{_slot_time(profile, slot)}", zone)
                now = utcnow()
                if now.astimezone(ZoneInfo(zone)).date() != day or now - due > timedelta(hours=6):
                    fail("DAILY_SLOT_EXPIRED")
                _check_product(conn, active_slug, profile["automation"])
            row = _new_entry(conn, account, profile, day, _timezone(conn, active_slug), slot)
            if profile["automation"]:
                from factory.backend.services.daily_episode import enqueue_in_profile

                result = {"entry_id": row["id"], "episode_job_id": enqueue_in_profile(conn, account, active_slug, row, profile)}
            else:
                job = _enqueue_preview(conn, account, row)
                result = {"entry_id": row["id"], "preview_job_id": job}
        except ReviewError as exc:
            result = {"outcome": "BLOCKED", "reason": exc.code}
        next_job = _next_tick(conn, account, profile, utcnow(), slot)
        conn.execute(profiles.update().where(profiles.c.account_id == account).values({key: next_job}))
        return result


def _source_runs(conn, account, digest=None):
    query = (select(PipelineRun.id, PipelineRun.title, PipelineRun.state, Artifact.sha256.label("source_sha256"))
             .join(Artifact, PipelineRun.source_artifact_id == Artifact.id)
             .where(PipelineRun.account_id == account, Artifact.account_id == account,
                    Artifact.artifact_class == "SOURCE_LOCAL", Artifact.state == "COMPLETE"))
    if digest is not None:
        query = query.where(Artifact.sha256 == digest)
    return [dict(r) for r in conn.execute(query.order_by(PipelineRun.id.desc()).limit(50)).mappings()]


def _brief_for_display(conn, row):
    brief = row["brief"]
    if all("name" in pin for pin in brief["cards"].values()):
        return brief
    # Historical briefs pin card digests without labels. Only read the same frozen storyboard.
    frozen = conn.scalar(select(CreativeVersion.payload).where(CreativeVersion.account_id == row["account_id"],
        CreativeVersion.kind == "plan", CreativeVersion.document_id == row["plan_id"],
        CreativeVersion.version == row["plan_version"]))
    if not frozen or frozen["sha256"] != row["plan_sha256"]:
        return brief
    cards = dict(brief["cards"])
    for key, pin in cards.items():
        source = frozen["document"]["cards"].get(key)
        if source and "name" not in pin and (source["version"], source["sha256"]) == (pin["version"], pin["sha256"]):
            cards[key] = {**pin, **_card_pin(source)}
    return {**brief, "cards": cards}


def _dto(conn, row):
    brief = _brief_for_display(conn, row)
    state = conn.scalar(select(Job.state).where(Job.id == row["job_id"])) if row["job_id"] else None
    run_result = None
    if row["run_id"]:
        run = conn.execute(select(PipelineRun.id, PipelineRun.state, PipelineRun.outcome_code,
                                  PipelineRun.config_snapshot).where(
            PipelineRun.id == row["run_id"], PipelineRun.account_id == row["account_id"])).one_or_none()
        if run:
            minimum = None
            if run.state == "FAILED" and run.outcome_code == "NO_ELIGIBLE_CANDIDATES":
                try:
                    minimum = frozen_selection(run.config_snapshot).duration.min_ms
                except SelectionSnapshotInvalid:
                    pass  # A legacy or inconsistent snapshot gives no verified duration limit.
            run_result = {"id": run.id, "state": run.state, "outcome_code": run.outcome_code,
                          "clip_min_ms": minimum}
    stage = ("MASTER_BOUND" if row["master"] else "IN_REVIEW" if row["run_id"] else
             "PREVIEW_READY" if row["preview_sha256"] else "PLANNED")
    return {"id": row["id"], "day": row["day"], "slot": row["slot"], "scheduled_at": row["scheduled_at"].isoformat(),
            "plan_name": brief["name"], "character_name": brief["cast"][0]["name"],
            "scenario": brief["scenario"], "brief": brief, "stage": stage, "job_state": state,
            **{k: row[k] for k in ("job_id", "preview_sha256", "run_id", "master", "source_mode",
                                    "source_sha256", "plan_id", "plan_version", "plan_sha256")},
            "run_result": run_result,
            "candidate_runs": _source_runs(conn, row["account_id"], row["preview_sha256"]) if row["preview_sha256"] else []}


def get_daily(engine, slug, before=None):
    with engine.connect() as conn:
        account = _account(conn, slug, active=False)
        options = []
        for r in conn.execute(select(CreativeVersion.document_id, CreativeVersion.version, CreativeVersion.payload)
                .where(CreativeVersion.account_id == account, CreativeVersion.kind == "plan")
                .order_by(CreativeVersion.document_id, CreativeVersion.version.desc())):
            doc = r.payload["document"]
            if doc["duration_s"] == 15:
                options.append({"id": r.document_id, "version": r.version,
                                "name": doc["plan"]["name"], "duration_s": doc["duration_s"]})
        history = select(entries).where(entries.c.account_id == account)
        if before:
            history = history.where(entries.c.day < str(before))
        # The existing date-only cursor must never split the last pair on a page.
        days = history.with_only_columns(entries.c.day).distinct().order_by(entries.c.day.desc()).limit(50)
        rows = conn.execute(history.where(entries.c.day.in_(days)).order_by(
            entries.c.day.desc(), entries.c.slot.desc())).mappings()
        return {"timezone": _timezone(conn, slug), "profile": _profile_dto(_profile(conn, account)),
                "plan_options": options, "entries": [_dto(conn, r) for r in rows],
                "source_runs": _source_runs(conn, account)}


def assign_once(engine, slug, day, plan_id, version, digest, timezone, confirmed):
    """Pin one manual Daily entry. Version zero denotes an account with no recurring profile."""
    if confirmed is not True:
        fail("DAILY_CONFIRMATION_REQUIRED", 422)
    with write_transaction(engine) as conn:
        account = _account(conn, slug)
        if kill_switch_engaged(conn):
            fail("SOCIAL_FACTORY_STOPPED")
        if _timezone(conn, slug) != timezone:
            fail("SOCIAL_ACCOUNT_TIMEZONE_CHANGED")
        frozen = _plan(conn, account, plan_id, version)
        if frozen["sha256"] != digest:
            fail("DAILY_PLAN_CHANGED")
        return _dto(conn, _assign_once_in(conn, account, day, plan_id, version, frozen, timezone))


def _assign_once_in(conn, account, day, plan_id, version, frozen, timezone, *, launch_origin=None, topic=None):
    digest = frozen["sha256"]
    previous = _entry_for_day(conn, account, day)
    if previous is not None:
        if (previous["profile_version"], previous["plan_id"], previous["plan_version"],
                previous["plan_sha256"]) != (0, plan_id, version, digest):
            fail("DAILY_DAY_ALREADY_PINNED")
        return previous
    if _profile(conn, account) is not None:
        # A saved profile owns the schedule, even while paused.
        fail("DAILY_USE_SAVED_PROFILE")
    instant = scheduled_utc(f"{day}T12:00", timezone)
    brief = make_brief(account, day, frozen, [topic] if topic else [], timezone)
    if launch_origin is not None:
        brief["launch_origin"] = launch_origin
    return _store_entry(conn, account, day, 0, plan_id, version, digest, instant, brief)


def prepare(engine, day, selected):
    if not 1 <= len(selected) <= 50 or len({row["slug"] for row in selected}) != len(selected):
        fail("DAILY_INVALID_ACCOUNT_SET", 422)
    with write_transaction(engine) as conn:
        result = []
        for selection in selected:
            slug = selection["slug"]
            owner = _account(conn, slug)
            profile = _profile(conn, owner)
            if not profile or profile["version"] != selection["expected_version"]:
                fail("DAILY_STALE_PROFILE")
            row = _new_entry(conn, owner, profile, day, _timezone(conn, slug))
            result.append({"slug": slug, **_dto(conn, row)})
        return result


def _enqueue_preview(conn, owner, row, previous=None):
    if row["job_id"] and previous is None:
        return row["job_id"]
    payload = {"entry_id": row["id"], "account_id": owner}
    if previous is not None:
        current = conn.execute(select(Job.state, Job.payload).where(Job.id == row["job_id"])).one_or_none()
        if current and current.payload.get("previous_job_id") == previous:
            return row["job_id"]
        if not current or row["job_id"] != previous or current.state not in (
                JobState.CANCELLED, JobState.FAILED, JobState.DEAD_LETTER):
            fail("DAILY_JOB_CHANGED")
        payload["previous_job_id"] = previous
    job = enqueue_in(conn, JobSpec(PREVIEW, ResourceClass.CPU, payload, account_id=owner))
    conn.execute(entries.update().where(entries.c.id == row["id"]).values(job_id=job.job_id))
    return job.job_id


def enqueue_preview(engine, slug, key, previous=None):
    with write_transaction(engine) as conn:
        owner = _account(conn, slug)
        row = _entry(conn, owner, key)
        _plan(conn, owner, row["plan_id"], row["plan_version"])
        _enqueue_preview(conn, owner, row, previous)
        return _dto(conn, _entry(conn, owner, key))


def render(ctx, provider: DailyPreviewProvider):
    payload = ctx.lease.payload
    owner = payload["account_id"]
    with ctx.engine.connect() as conn:
        row = _entry(conn, owner, payload["entry_id"])
        if row["job_id"] != ctx.lease.job_id:
            fail("DAILY_JOB_CHANGED")
        if row["preview_sha256"]:
            return {"sha256": row["preview_sha256"], "mode": "MOCK_TIMING"}
        _plan(conn, owner, row["plan_id"], row["plan_version"])
    ctx.check_cancelled()
    data = provider.render(ctx.settings, row["brief"], ctx.cancel)
    digest = sha256_hex(data)
    with write_transaction(ctx.engine) as conn:
        _fenced(conn, ctx.lease)
        if not conn.scalar(select(Account.id).where(Account.id == owner, Account.status == "ACTIVE")):
            fail("SOCIAL_ACCOUNT_INACTIVE")
        _plan(conn, owner, row["plan_id"], row["plan_version"])
        if not conn.scalar(select(CreativeReference.digest).where(CreativeReference.account_id == owner,
                                                               CreativeReference.digest == digest)):
            conn.execute(CreativeReference.__table__.insert().values(account_id=owner, digest=digest,
                                                                     media_type="video/mp4", data=data))
        conn.execute(entries.update().where(entries.c.id == row["id"]).values(preview_sha256=digest))
    return {"sha256": digest, "mode": "MOCK_TIMING"}


@register(PREVIEW)
def preview_worker(ctx):
    return render(ctx, TimingPreview())


def preview_bytes(engine, slug, key):
    with engine.connect() as conn:
        owner = _account(conn, slug)
        row = _entry(conn, owner, key)
        _plan(conn, owner, row["plan_id"], row["plan_version"])
        data = conn.scalar(select(CreativeReference.data).where(CreativeReference.account_id == owner,
                           CreativeReference.digest == row["preview_sha256"]))
        if not data or sha256_hex(data) != row["preview_sha256"]:
            fail("DAILY_PREVIEW_UNAVAILABLE", 404)
        return data


def production_packet(engine, slug, key, *, connection=None):
    """Export locally authored directions from this entry and its exact frozen plan."""
    with (nullcontext(connection) if connection is not None else engine.connect()) as conn:
        account = _account(conn, slug)
        row = _entry(conn, account, key)
        frozen = _plan(conn, account, row["plan_id"], row["plan_version"])
        if frozen["sha256"] != row["plan_sha256"]:
            fail("DAILY_PLAN_CHANGED")
        doc, brief = frozen["document"], row["brief"]
        actors = [a for a in (doc["character"], doc.get("second_character")) if a]
        cast = [{"id": a["id"], "version": a["version"], "sha256": a["sha256"],
                 "name": a["payload"]["name"], "traits": a["payload"]["traits"]} for a in actors]
        shots = []
        for direction, compiled in zip(brief["shots"], doc["shots"], strict=True):
            refs = [{k: ref[k] for k in ("digest", "role", "media", "character_id", "character_version")}
                    for ref in compiled["references"]]
            shot = {**direction, "number": compiled["number"], "prompt": compiled["prompt"],
                    "references": refs, "warnings": compiled["warnings"]}
            if "stage_plan" in compiled:
                shot["stage_plan"] = compiled["stage_plan"]
            shots.append(shot)
        packet = {
            "schema": "factory.daily-production.v1", "account_slug": slug, "entry_id": key,
            "plan_id": row["plan_id"], "plan_version": row["plan_version"],
            "plan_sha256": row["plan_sha256"], "brief_key": brief["key"], "day": row["day"],
            "duration_s": doc["duration_s"], "ratio": doc["plan"]["ratio"], "language": brief["language"],
            "scenario": brief["scenario"], "cast": cast, "shots": shots,
            "external_transfer_authorized": False, "publication_authorized": False,
        }
        return {**packet, "packet_sha256": hash_payload(packet)}


def bind_run(engine, paths, slug, key, run_id, confirmed_source_sha256):
    query = (select(Artifact.id, Artifact.sha256, Artifact.rel_path, Artifact.size_bytes)
             .join(PipelineRun, PipelineRun.source_artifact_id == Artifact.id)
             .where(PipelineRun.id == run_id, PipelineRun.account_id == Artifact.account_id,
                    Artifact.artifact_class == "SOURCE_LOCAL", Artifact.state == "COMPLETE"))
    with engine.connect() as conn:
        account = _account(conn, slug)
        row = _entry(conn, account, key)
        query = query.where(Artifact.account_id == account)
        source = conn.execute(query).mappings().one_or_none()
        if not source:
            fail("DAILY_RUN_NOT_FOUND", 404)
        digest = source["sha256"]
        preview_match = row["preview_sha256"] == digest
        if (not preview_match or confirmed_source_sha256 is not None) and confirmed_source_sha256 != digest:
            fail("DAILY_SOURCE_CONFIRMATION_REQUIRED")
    try:
        intact = verify_complete(paths, account, source)
    except (OSError, UnsafePath):
        intact = False
    if not intact:
        fail("DAILY_SOURCE_MISMATCH")
    with write_transaction(engine) as conn:
        _account(conn, slug)
        row = _entry(conn, account, key)
        if conn.execute(query).mappings().one_or_none() != source:
            fail("DAILY_SOURCE_MISMATCH")
        if row["run_id"] and row["run_id"] != run_id:
            fail("DAILY_RUN_ALREADY_BOUND")
        existing = conn.scalar(select(entries.c.id).where(entries.c.account_id == account, entries.c.run_id == run_id))
        if existing and existing != key:
            fail("DAILY_RUN_ALREADY_BOUND")
        _plan(conn, account, row["plan_id"], row["plan_version"])
        if row["run_id"] == run_id:
            if row["source_sha256"] != digest:
                fail("DAILY_SOURCE_MISMATCH")
            return _dto(conn, row)
        conn.execute(entries.update().where(entries.c.id == key).values(
            run_id=run_id, source_sha256=digest, source_mode="PREVIEW" if preview_match else "OPERATOR"))
        return _dto(conn, _entry(conn, account, key))


def bind_master(engine, paths, slug, key, selected, expected_previous=None):
    with engine.connect() as conn:
        account = _account(conn, slug)
        row = _entry(conn, account, key)
        if row["brief"].get("monetization"):
            fail("DAILY_REHEARSAL_REVIEW_ONLY")
        if not row["run_id"]:
            fail("DAILY_RUN_REQUIRED")
    checked = check_publication_master(engine, paths, account, selected["item_id"], selected["edit_id"],
                                       selected["artifact_id"], social_mock=True)
    with write_transaction(engine) as conn:
        _account(conn, slug)
        row = _entry(conn, account, key)
        _plan(conn, account, row["plan_id"], row["plan_version"])
        binding = confirm_publication_master(conn, account, checked, social_mock=True)
        if any(binding[k] != selected[k] for k in ("sha256", "decision_id", "rights_version")):
            fail("DAILY_MASTER_CHANGED")
        source = conn.scalar(select(Artifact.sha256).where(Artifact.id == binding["source_artifact_id"], Artifact.account_id == account))
        item_run = conn.scalar(select(ContentItem.pipeline_run_id).where(ContentItem.id == selected["item_id"],
                                                                        ContentItem.account_id == account))
        edit = conn.scalar(select(EditDocumentVersion.payload).where(EditDocumentVersion.id == selected["edit_id"]))
        if source != row["source_sha256"] or item_run != row["run_id"]:
            fail("DAILY_SOURCE_MISMATCH")
        if edit["range"]["end_us"] - edit["range"]["start_us"] != 15_000_000:
            fail("DAILY_MASTER_MUST_BE_15_SECONDS")
        if row["master"] == selected:
            return _dto(conn, row)
        if row["master"] != expected_previous:
            fail("DAILY_MASTER_HANDOFF_CHANGED")
        conn.execute(entries.update().where(entries.c.id == key).values(master=selected))
        return _dto(conn, _entry(conn, account, key))


def confirm_daily_for_publication(conn, account, run_id, master):
    """A daily-owned run can publish only its explicitly handed-off, still permitted master."""
    if run_id is None:
        return
    row = conn.execute(select(entries.c.plan_id, entries.c.plan_version, entries.c.master, entries.c.brief).where(
        entries.c.account_id == account, entries.c.run_id == run_id)).mappings().one_or_none()
    if row is None:
        snapshot = conn.scalar(select(PipelineRun.config_snapshot).where(PipelineRun.id == run_id,
                                                                         PipelineRun.account_id == account))
        if ((snapshot or {}).get("whole") or {}).get("method") == "LOCAL_REFERENCE_EDIT":
            fail("DAILY_MASTER_HANDOFF_REQUIRED")
        return
    if row["brief"].get("monetization"):
        fail("DAILY_REHEARSAL_REVIEW_ONLY")
    if not row["master"] or any(master.get(k) != v for k, v in row["master"].items()):
        fail("DAILY_MASTER_HANDOFF_REQUIRED")
    _plan(conn, account, row["plan_id"], row["plan_version"])
