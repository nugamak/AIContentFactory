"""A one-off Daily assignment and local edit quote for a saved workflow template."""
from factory.backend.core.ids import hash_payload
from factory.backend.database.base import write_transaction
from factory.backend.jobs.control import kill_switch_engaged
from factory.backend.services import daily_tools, social_daily as daily
from factory.backend.services.social_time import scheduled_utc

ORIGIN = "LOCAL_TEMPLATE"


def is_template(row):
    return row["brief"].get("launch_origin") == ORIGIN


def _quote(conn, settings, scope):
    readiness = daily_tools.inspect_task(settings, "edit")["state"]
    stopped = kill_switch_engaged(conn)
    summary = {
        "provider": {"id": "ffmpeg-local", "resource": "CPU", "readiness": readiness},
        "cost": {"provider_charge_micros": 0, "external_calls": False},
        "blocker": "SOCIAL_FACTORY_STOPPED" if stopped else
                   "DAILY_TEMPLATE_EDIT_UNAVAILABLE" if readiness != "FILES_FOUND" else None,
    }
    return {**summary, "preflight_sha256": hash_payload({"schema": 1, "scope": scope, **summary})}


def _context(conn, settings, slug, day, plan_id, plan_version, expected_digest):
    account = daily._account(conn, slug)
    current = daily._plan(conn, account, plan_id, plan_version)
    if current["sha256"] != expected_digest:
        daily.fail("DAILY_TEMPLATE_PLAN_CHANGED")
    document = current["document"]
    plan = document["plan"]
    workflow = plan.get("workflow")
    card = document["cards"].get(workflow)
    if not card or card.get("snapshot", {}).get("kind") != "workflow":
        daily.fail("DAILY_TEMPLATE_REQUIRED", 422)
    plan_pin = {"id": plan_id, "version": plan_version, "sha256": current["sha256"],
                "name": plan["name"], "ratio": plan["ratio"], "duration_s": document["duration_s"],
                "shot_count": len(document["shots"]),
                "template": {"id": workflow, **daily._card_pin(card)}}
    existing = daily._entry_for_day(conn, account, day)
    if existing is not None and not (
        is_template(existing) and existing["plan_id"] == plan_id
        and existing["plan_version"] == plan_version and existing["plan_sha256"] == expected_digest
    ):
        daily.fail("DAILY_DAY_ALREADY_PINNED")
    timezone = daily._timezone(conn, slug)
    profile = daily._profile(conn, account)
    profile_pin = profile["version"] if profile and profile["enabled"] else None
    scope = ["template-assignment", account, str(day), timezone, plan_pin, profile_pin]
    return (account, current, existing, timezone,
            {"plan": plan_pin, "day": str(day), "scheduled_profile_enabled": profile_pin is not None,
             "entry": daily._dto(conn, existing) if existing is not None else None, **_quote(conn, settings, scope)})


def preflight(engine, settings, slug, day, plan_id, plan_version, expected_digest):
    with engine.connect() as conn:
        return _context(conn, settings, slug, day, plan_id, plan_version, expected_digest)[-1]


def prepare(engine, settings, slug, day, plan_id, plan_version, expected_digest, preflight_sha256):
    with write_transaction(engine) as conn:
        account, frozen, existing, timezone, check = _context(
            conn, settings, slug, day, plan_id, plan_version, expected_digest)
        if existing is not None:
            return daily._dto(conn, existing)
        if check["blocker"]:
            daily.fail(check["blocker"])
        if check["preflight_sha256"] != preflight_sha256:
            daily.fail("DAILY_TEMPLATE_CHECK_CHANGED")
        instant = scheduled_utc(f"{day}T12:00", timezone)
        brief = daily.make_brief(account, day, frozen, [], timezone)
        brief["launch_origin"] = ORIGIN
        # A standalone entry occupies the existing account/day slot without changing the saved profile or its timer.
        row = daily._store_entry(conn, account, day, 0, plan_id, plan_version, expected_digest, instant, brief)
        return daily._dto(conn, row)


def edit_quote(conn, settings, row, packet):
    scope = ["template-local-edit", row["account_id"], row["id"], packet["packet_sha256"]]
    return _quote(conn, settings, scope)
