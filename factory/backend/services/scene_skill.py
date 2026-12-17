"""One inert, account-owned writing instruction for the existing local scene editor."""
import re
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.orm import Session

from factory.backend.api.routes import creative
from factory.backend.core.ids import hash_payload
from factory.backend.creative import local_script
from factory.backend.creative.models import CreativeVersion
from factory.backend.database.base import write_transaction
from factory.backend.services import social_daily as daily

KIND = "scene_skill"


def _key(account):
    return str(uuid5(NAMESPACE_URL, f"urn:kadrdeck:scene-skill:{account}"))


def _spec(purpose, instruction):
    # This pilot accepts short Russian prose only. No imports, interpolation,
    # credentials, tool arguments or model settings from a saved instruction.
    for value, size in ((purpose, 64), (instruction, 240)):
        if (not isinstance(value, str) or not 1 <= len(value) <= size
                or not re.fullmatch(r"[А-Яа-яЁё ,.!?«»—–-]+", value)
                or not any(c.isalpha() for c in value)):
            daily.fail("SCENE_SKILL_TEXT", 422)
    return {
        "schema": "scene-skill/1", "purpose": purpose, "instruction": instruction,
        "context": ["story_goal", "fictional_actor", "selected_shot"],
        "tools": [], "output": ["scene", "action", "dialogue"],
        "model_sha256": local_script.MODEL_SHA, "external_budget_micros": 0,
    }


def _read(conn, account, version=None):
    key = _key(account)
    query = select(CreativeVersion.version, CreativeVersion.payload, CreativeVersion.digest).where(
        CreativeVersion.account_id == account, CreativeVersion.kind == KIND, CreativeVersion.document_id == key)
    if version is not None:
        query = query.where(CreativeVersion.version == version)
    row = conn.execute(query.order_by(CreativeVersion.version.desc()).limit(1)).first()
    if not row:
        return None
    data = row.payload
    if (not isinstance(data, dict) or row.digest != hash_payload(data)
            or data != _spec(data.get("purpose"), data.get("instruction"))):
        daily.fail("SCENE_SKILL_CHANGED")
    return {"id": key, "version": row.version, "sha256": row.digest, "payload": data}


def get(engine, slug):
    with engine.connect() as conn:
        return _read(conn, daily._account(conn, slug))


def save(engine, slug, body):
    with write_transaction(engine) as conn:
        account = daily._account(conn, slug)
        spec = _spec(body["purpose"], body["instruction"])
        current = _read(conn, account)
        if current and current["payload"] == spec and body["expected"] == current["version"]:
            return current
        with Session(conn) as session:
            return creative.append(session, account, KIND, _key(account), body["expected"], spec)


def verify(conn, account, request):
    pin = request.get("skill")
    if pin is None:
        return
    row = _read(conn, account, pin["version"])
    if (not row or request["source"]["mode"] != "scene"
            or pin != {k: row[k] for k in ("id", "version", "sha256")}
            or request["instruction"] != row["payload"]["instruction"]):
        daily.fail("SCENE_SKILL_CHANGED")


def current(conn, account, pin):
    if pin is None:
        return True
    latest = _read(conn, account)
    return bool(latest and pin == {key: latest[key] for key in ("id", "version", "sha256")})
