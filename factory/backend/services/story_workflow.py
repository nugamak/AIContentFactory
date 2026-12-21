"""One closed Studio lane projected onto an existing, enabled Daily profile."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from factory.backend.api.routes import creative
from factory.backend.core.ids import hash_payload
from factory.backend.creative import local_script
from factory.backend.creative.models import CreativeVersion
from factory.backend.database.base import write_transaction
from factory.backend.jobs.control import kill_switch_engaged
from factory.backend.services import social_daily as daily

KIND = "daily_story"
LANE = ["idea", "script", "frames", "video", "voice", "edit", "review"]
PORTS = ["brief", "script", "shots", "takes", "voiced", "master"]


def _revision(conn, account, key, version=None):
    rows = select(CreativeVersion.version, CreativeVersion.digest, CreativeVersion.payload).where(
        CreativeVersion.account_id == account, CreativeVersion.document_id == key, CreativeVersion.kind == KIND)
    if version is not None:
        rows = rows.where(CreativeVersion.version == version)
    row = conn.execute(rows.order_by(CreativeVersion.version.desc()).limit(1)).first()
    if row and row.digest != hash_payload(row.payload):
        daily.fail("DAILY_WORKFLOW_CORRUPT")
    return row


def _pin(key, row):
    return {"id": key, "version": row.version, "sha256": row.digest}


def eligible(frozen, required_voice=None):
    plan = frozen["document"]
    shots = plan["shots"]
    actor = plan["character"]
    voice = actor and actor["payload"].get("avatar_voice")
    return not (plan["plan"]["ratio"] != "9:16" or plan["plan"]["language"] != "ru"
            or plan.get("second_character") or not voice or not voice.startswith("piper-")
            or actor["payload"].get("person") != "fictional" or len(shots) != 3
            or any(s["operation"] != "direct" or s["references"] or
                   (s["start_s"], s["end_s"]) != (5*i, 5*i+5) for i, s in enumerate(shots))) and (
                    required_voice is None or voice == required_voice)


def template(frozen):
    if not eligible(frozen):
        daily.fail("EPISODE_UNSUPPORTED_TEMPLATE", 422)
    actor = frozen["document"]["character"]
    return actor, actor["payload"]["avatar_voice"]


def _document(account, profile, frozen):
    policy = profile["automation"]
    plan = frozen["document"]
    actor, voice = template(frozen)
    return {
        "schema": "daily-story/1", "account_id": account, "profile_version": profile["version"],
        "steps": LANE, "ports": PORTS, "topics": profile["topics"], "timezone": profile["timezone"],
        "times": [profile["local_time"], profile["second_local_time"]],
        "plan": {"id": profile["plan_id"], "version": profile["plan_version"], "sha256": frozen["sha256"],
                 "name": plan["plan"]["name"]},
        "actor": {"id": actor["id"], "version": actor["version"], "sha256": hash_payload(actor["payload"])},
        "voice": voice, "product_sha256": policy["monetization"]["product_sha256"],
        "policy_sha256": hash_payload(policy), "writer_sha256": local_script.MODEL_SHA,
        "writer_seed": policy.get("writer_seed"), "video": policy["wan_profile"],
        "continuity": policy["continuity"], "captions": policy["captions"],
        "banner": {k: v for k, v in policy["partner_banner"].items() if k != "evidence"},
        "output": "LOCAL_REVIEW", "max_external_cost_usd_micros": 0,
    }


def _offer(conn, slug):
    account = daily._account(conn, slug)
    profile = daily._profile(conn, account)
    if not profile or not profile["enabled"] or not profile["second_local_time"] or not daily._owned(profile["automation"]):
        daily.fail("DAILY_WORKFLOW_PROFILE_REQUIRED", 422)
    if daily._timezone(conn, slug) != profile["timezone"]:
        daily.fail("SOCIAL_ACCOUNT_TIMEZONE_CHANGED")
    if kill_switch_engaged(conn):
        daily.fail("SOCIAL_FACTORY_STOPPED")
    daily._check_product(conn, slug, profile["automation"])
    key = profile["plan_id"]
    frozen = daily._plan(conn, account, key, profile["plan_version"])
    spec = _document(account, profile, frozen)
    last = _revision(conn, account, key)
    expected = last.version if last else 0
    return {"document": spec, "previous_version": expected,
            "current": _pin(key, last) if last and last.payload == spec else None,
            "quote_sha256": hash_payload(["daily-story/1", spec, expected])}


def proposal(engine, slug):
    with engine.connect() as conn:
        return _offer(conn, slug)


def bind(engine, slug, body):
    """Only explicit confirmation binds an immutable revision. Never enqueue here."""
    if body["steps"] != LANE or not body["confirmed"]:
        daily.fail("DAILY_WORKFLOW_INCOMPATIBLE", 422)
    with write_transaction(engine) as conn:
        quote = _offer(conn, slug)
        spec = quote["document"]
        expected = quote["previous_version"]
        if quote["current"]:
            # Lost response. Accept only the same check, including the version before the append.
            if body["quote_sha256"] in (quote["quote_sha256"], hash_payload(["daily-story/1", spec, expected-1])):
                return quote["current"]
        if body["quote_sha256"] != quote["quote_sha256"]:
            daily.fail("DAILY_WORKFLOW_STALE")
        with Session(conn) as session:
            row = creative.append(session, spec["account_id"], KIND, spec["plan"]["id"], expected, spec)
            return {k: row[k] for k in ("id", "version", "sha256")}


def binding(conn, account, profile, frozen):
    """Profile edits leave old revisions readable but do not inherit their binding."""
    if not daily._owned(profile["automation"]):
        return None
    key = profile["plan_id"]
    row = _revision(conn, account, key)
    if not row or row.payload["profile_version"] != profile["version"]:
        return None
    if row.payload != _document(account, profile, frozen):
        daily.fail("DAILY_WORKFLOW_STALE")
    return _pin(key, row)


def verify_job(conn, payload):
    """A later revision never substitutes its contract for a running episode."""
    pin = payload["brief"].get("story_workflow")
    if not pin:
        return
    row = _revision(conn, payload["account"], pin["id"], pin["version"])
    if not row or pin != _pin(payload["template_id"], row):
        daily.fail("DAILY_WORKFLOW_CORRUPT")
    spec = row.payload
    if (spec["account_id"] != payload["account"] or spec["steps"] != LANE or spec["ports"] != PORTS
            or spec["profile_version"] != payload["profile_version"]
            or spec["plan"]["sha256"] != payload["template_sha256"]
            or spec["plan"]["version"] != payload["template_version"]
            or spec["writer_sha256"] != local_script.MODEL_SHA
            or spec["policy_sha256"] != hash_payload(payload["policy"])):
        daily.fail("DAILY_WORKFLOW_STALE")
    return spec
