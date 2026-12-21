"""Read the current local workspace in bounded pages without probing providers or running jobs."""
from collections import defaultdict

from sqlalchemy import func, select

from factory.backend.config.enums import EntityStatus
from factory.backend.core.ids import hash_payload, utcnow
from factory.backend.creative.models import CreativeVersion
from factory.backend.database.models import Account, Job, PlatformConnection
from factory.backend.jobs.control import kill_switch_engaged
from factory.backend.jobs.states import ACTIVE, LEASABLE
from factory.backend.services import social_daily, story_workflow
from factory.backend.services.autopilot import ATTENTION
from factory.backend.services.social_daily_tables import profiles
from factory.backend.services.social_tables import links


def _destinations(conn, ids):
    """Report registration counts. Neither a declaration nor a mock grant proves access."""
    groups = defaultdict(list)
    for table, kind in ((PlatformConnection.__table__, "DECLARED"), (links, "MOCK")):
        account, platform = table.c.account_id, table.c.platform
        statement = (select(account, platform, func.count()).where(account.in_(ids))
                     .group_by(account, platform).order_by(platform))
        if table is links:
            statement = statement.where(links.c.auth_state == "MOCK_GRANTED")
        for key, name, count in conn.execute(statement):
            groups[key].append({"platform": name, "kind": kind, "count": count})
    return groups


def _jobs(conn, ids, states):
    """Return bounded summaries per account, never payloads, worker tokens, prompts or raw errors."""
    priority = Job.state.in_(ACTIVE) if states != ATTENTION else Job.state == "PUBLISH_STATUS_UNKNOWN"
    rank = func.row_number().over(partition_by=Job.account_id,
                                  order_by=(priority.desc(), Job.updated_at.desc(), Job.id.desc()))
    recent = select(Job.account_id, Job.id, Job.stage, Job.state, rank.label("rank")).where(
        Job.account_id.in_(ids), Job.state.in_(states)).subquery()
    found = defaultdict(list)
    for row in conn.execute(select(recent).where(recent.c.rank <= 5).order_by(recent.c.rank)):
        found[row.account_id].append({"job_id": row.id, "stage": row.stage, "state": row.state})
    return found


def _workflows(conn, ids):
    """Only expose the saved binding for this exact profile revision. Execution still needs live preflight."""
    doc = CreativeVersion
    rank = func.row_number().over(partition_by=doc.account_id, order_by=doc.version.desc())
    latest = select(doc.account_id, doc.document_id, doc.version, doc.digest, doc.payload,
                    profiles.c.version.label("profile_version"), rank.label("rank")).join(
        profiles, (doc.document_id == profiles.c.plan_id) & (doc.account_id == profiles.c.account_id)
    ).where(doc.kind == story_workflow.KIND, doc.account_id.in_(ids)).subquery()
    result = {}
    for row in conn.execute(select(latest).where(latest.c.rank == 1)):
        value = row.payload
        if (isinstance(value, dict) and value.get("account_id") == row.account_id
                and value.get("profile_version") == row.profile_version and hash_payload(value) == row.digest):
            result[row.account_id] = (row.document_id, row.version, row.digest)
    return result


def _times(profile, ticks, runnable):
    if not profile:
        return []
    slots = []
    for index, key in enumerate(("tick_job_id", "second_tick_job_id"), start=1):
        if index == 2 and not profile["second_local_time"]:
            continue
        tick = ticks.get((profile["account_id"], profile[key]))
        valid = (tick and isinstance(tick.payload, dict) and tick.payload.get("account_id") == profile["account_id"]
                 and tick.payload.get("version") == profile["version"] and tick.payload.get("slot", 1) == index)
        slots.append({"slot": index, "time": social_daily._slot_time(profile, index),
                      "state": tick.state if valid else None,
                      "next": tick.next_attempt_at if runnable and valid and tick.state in LEASABLE else None})
    return slots


def page(engine, after, limit):
    checked = utcnow()
    with engine.connect() as conn:
        # Same scope as account_service.list_accounts on this single-owner local desktop.
        scope = select(Account.id, Account.name, Account.slug, Account.status).where(
            Account.status != EntityStatus.ARCHIVED.value)
        if after is not None:
            scope = scope.where(Account.slug > after)
        accounts = conn.execute(scope.order_by(Account.slug).limit(limit+1)).all()
        paused = kill_switch_engaged(conn)
        result = {"schema": "factory.control/1", "checked_at": checked, "paused": paused,
                  "next_after": accounts[limit-1].slug if len(accounts) > limit else None, "items": []}
        if not accounts:
            return result
        ids = [row.id for row in accounts[:limit]]
        daily = {r["account_id"]: r for r in conn.execute(select(profiles).where(
            profiles.c.account_id.in_(ids))).mappings()}
        keys = [p[k] for p in daily.values() for k in ("tick_job_id", "second_tick_job_id") if p[k]]
        ticks = {(r.account_id, r.id): r for r in conn.execute(select(
            Job.id, Job.account_id, Job.payload, Job.next_attempt_at, Job.state).where(
            Job.account_id.in_(ids), Job.id.in_(keys), Job.stage == social_daily.TICK))}
        pins = _workflows(conn, ids)
        links_by_account = _destinations(conn, ids)
        jobs = _jobs(conn, ids, ACTIVE | LEASABLE)
        attention = _jobs(conn, ids, ATTENTION)
        for row in accounts[:limit]:
            profile = daily.get(row.id)
            enabled = bool(profile and profile["enabled"])
            running = enabled and row.status == EntityStatus.ACTIVE.value and not paused
            slots = _times(profile, ticks, running)
            workflow, version, digest = pins.get(row.id, (None, None, None))
            result["items"].append({
                "slug": row.slug, "name": row.name, "status": row.status,
                "timezone": profile["timezone"] if profile else None, "enabled": enabled,
                "profile_version": profile["version"] if profile else None,
                "daily_goal": len(slots) if enabled else 0, "slots": slots,
                "next_run_at": min((s["next"] for s in slots if s["next"]), default=None),
                "workflow_id": workflow, "version_id": version, "workflow_sha256": digest,
                "run_id": None, "node_id": None, "social_profiles": links_by_account[row.id],
                "jobs": jobs[row.id], "errors": attention[row.id],
                "permissions": {"read": True, "bulk": False, "publish": False},
                "masters_ready": None, "confirmed_deliveries": None,
                "spend": None, "currency": None, "budget_remaining": None,
            })
        return result
