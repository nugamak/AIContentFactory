"""Exercise the local tool on real saved versions. No MCP transport, paid call or rendering."""
from dataclasses import replace
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import event, select, update

from factory.backend.core.ids import canonical_json, hash_payload
from factory.backend.creative.models import CreativeVersion
from factory.backend.database.base import make_engine
from factory.backend.database.models import Account, Job
from factory.backend.review.service import account_id
from factory.backend.services import story_workflow, studio_episode, tool_gateway as tools
from test_creative_library import ROOT, UI, character, plan, studio  # noqa: F401
from test_social_daily import ok
from test_studio_episode import API, TOPIC, draft, start


def gateway(db, slug="gaming"):
    return tools.ToolGateway(engine=db, slug=slug, account_id=account_id(db, slug))


def grant(gw):
    return replace(gw, permission="READ", approved_sha256=gw.manifest()["sha256"])


def denied(gw, args, code, name=tools.INSPECT):
    with pytest.raises(tools.ToolError) as error:
        gw.call(name, args)
    assert error.value.code == str(error.value) == code


def test_inspect_pinned_episode_and_frozen_direction_without_writes(studio):
    api, db = studio
    body = draft(api)
    v1 = ok(api.post(API, headers=UI, json=body))
    first = start(v1)["pin"]
    actor, _ = character(api, avatar_voice="piper-denis-ru/1")
    board = plan(actor)
    board.update(language="ru", profile="structured_previs", director={"strength": "strong"})
    board["shots"][0].update(director={"axis": "left", "move_cue": "Private cue", "focal_subject": "case"})
    board["shots"][1].update(director={"axis": "right", "continues_scene": True})
    url = f"{ROOT}/plans/{body['plan_id']}?expected="
    frozen = ok(api.put(url + "1", headers=UI, json=board))["payload"]
    body.update(plan_version=2, plan_sha256=frozen["sha256"], expected_version=1)
    body["graph"]["revision"] = 17
    body["graph"]["nodes"].reverse()
    second = start(ok(api.post(API, headers=UI, json=body)))["pin"]
    board["director"] = {"enabled": False}
    ok(api.put(url + "2", headers=UI, json=board))
    gw = grant(gateway(db))
    queries = []
    event.listen(db, "before_cursor_execute", lambda conn, cur, sql, *rest: queries.append(sql.split()[0]))
    result = gw.call(tools.INSPECT, second)
    assert result["steps"] == story_workflow.LANE
    assert result["pin"] == second and result["graph_revision"] == 17
    assert result["plan"] == {"id": body["plan_id"], "version": 2, "sha256": frozen["sha256"]}
    assert result["director"] == {"enabled": True, "groups": ["camera", "frame"],
                                  "directed_shots": 2, "warning_count": 1}
    assert result["external_cost_micros"] == 0 and result["output"] == "LOCAL_REVIEW"
    out = canonical_json(result)
    assert all(value not in out for value in (TOPIC, actor, "Private cue", "Studio sequence", "prompt"))
    assert len(out.encode("utf-8")) <= gw.manifest()["max_result_bytes"]
    old = gw.call(tools.INSPECT, first)
    assert old["plan"]["version"] == 1 and old["pin"] == first and not old["director"]["enabled"]
    assert gw.call(tools.INSPECT, second) == result
    assert queries.count("SELECT") == 9 and set(queries) <= {"BEGIN", "SELECT"}


def test_default_off_strict_input_and_manifest_pin_before_db(studio):
    _, db = studio
    gw = gateway(db)
    manifest = gw.manifest()
    assert manifest["tool"]["parameters"]["additionalProperties"] is False
    assert manifest["output_schema"]["additionalProperties"] is False
    assert manifest["kind"] == "READ" and manifest["side_effects"] is False
    assert manifest["external_cost_micros"] == 0
    manifest["tool"]["name"] = "run"
    modified = hash_payload([gw.account_id, gw.slug, {k: v for k, v in manifest.items() if k != "sha256"}])
    assert gw.manifest()["tool"]["name"] == tools.INSPECT
    args = {"id": "00000000-0000-0000-0000-000000000000", "version": 1, "sha256": "a" * 64}
    event.listen(db, "before_cursor_execute", lambda *a: pytest.fail("No database access here"))
    denied(gw, args, "TOOL_ACCESS_DENIED")
    denied(replace(gw, approved_sha256=manifest["sha256"]), args, "TOOL_ACCESS_DENIED")
    denied(replace(gw, permission="READ"), args, "TOOL_MANIFEST_CHANGED")
    denied(replace(grant(gw), approved_sha256=modified), args, "TOOL_MANIFEST_CHANGED")
    denied(grant(gw), args, "TOOL_ACCESS_DENIED", name="run")
    for arg in [None, {}, {"pin": args}, *({**args, "version": v} for v in [True, 1.0, "1", 0, 2**31]),
                {**args, "sha256": "b" * 65}, {**args, "id": "../path"}, {**args, "account": "food"},
                {**args, "permission": "READ"}, {**args, "url": "https://example.invalid"}]:
        denied(grant(gw), arg, "TOOL_ARGUMENTS_INVALID")


def test_foreign_arguments_replayed_grant_and_disabled_account(studio):
    api, db = studio
    args = start(ok(api.post(API, headers=UI, json=draft(api))))["pin"]
    a, b = grant(gateway(db)), grant(gateway(db, "food"))
    denied(b, args, "TOOL_REVISION_UNAVAILABLE")
    denied(replace(b, approved_sha256=a.approved_sha256), args, "TOOL_MANIFEST_CHANGED")
    denied(grant(replace(a, slug=b.slug)), args, "TOOL_ACCESS_DENIED")
    denied(a, {**args, "version": 2}, "TOOL_REVISION_UNAVAILABLE")
    denied(a, {**args, "sha256": "f" * 64}, "TOOL_REVISION_UNAVAILABLE")
    assert a.call(tools.INSPECT, args)["pin"] == args
    with db.begin() as conn:
        conn.execute(update(Account).where(Account.id == a.account_id).values(status="PAUSED"))
    denied(a, args, "TOOL_ACCESS_DENIED")


@pytest.mark.parametrize("kind", [studio_episode.KIND, "plan"])
def test_changed_payload_never_falls_back_to_latest(studio, kind):
    api, db = studio
    args = start(ok(api.post(API, headers=UI, json=draft(api))))["pin"]
    gw = grant(gateway(db))
    with db.begin() as conn:
        version = CreativeVersion
        where = (version.account_id == gw.account_id, version.kind == kind)
        data = conn.scalar(select(version.payload).where(*where))
        if kind == "plan":
            data["document"]["plan"]["name"] = "Private instruction"
            data["sha256"] = hash_payload(data["document"])
        else:
            data["topic"] = "Private instruction"
        conn.execute(update(version).where(*where).values(payload=data, digest=hash_payload(data)))
    denied(gw, args, "TOOL_REVISION_UNAVAILABLE")


def test_recheck_consent_and_size_before_return(studio, monkeypatch):
    api, db = studio
    args = start(ok(api.post(API, headers=UI, json=draft(api))))["pin"]
    gw = grant(gateway(db))
    expected = gw.call(tools.INSPECT, args)

    def revoked(*_):
        raise HTTPException(422, {"code": "LOCAL_CONSENT_EXPIRED"})

    with monkeypatch.context() as change:
        change.setattr(tools.daily, "consent_for", revoked)
        denied(gw, args, "TOOL_REVISION_UNAVAILABLE")
    with monkeypatch.context() as change:
        change.setattr(tools, "MAX_RESULT_BYTES", 64)
        denied(gw, args, "TOOL_MANIFEST_CHANGED")
        denied(grant(gw), args, "TOOL_RESULT_LIMIT")
    assert gw.call(tools.INSPECT, args) == expected


def test_reopen_scheduled_episode_does_not_change_its_job(studio, monkeypatch):
    api, db = studio
    version = ok(api.post(API, headers=UI, json=draft(api)))
    args = start(version)["pin"]
    reader = grant(gateway(db))
    expected = reader.call(tools.INSPECT, args)
    due = studio_episode.daily.scheduled_utc(f"{version['day']}T10:10", version["timezone"])
    monkeypatch.setattr(studio_episode.daily, "utcnow", lambda: due - timedelta(minutes=5))
    monkeypatch.setattr(studio_episode, "_local", lambda s, v: object.__setattr__(s, "desktop_cycle_sha", "a" * 64))
    receipt = ok(api.post(API + "/schedule", headers=UI, json={**start(version), "local_time": "10:10"}))
    with db.connect() as conn:
        before = conn.execute(select(Job.__table__)).mappings().one()
        assert before["id"] == receipt["job_id"] and before["attempts"] == 0
    reopened = make_engine(str(db.url))
    try:
        assert replace(reader, engine=reopened).call(tools.INSPECT, args) == expected
    finally:
        reopened.dispose()
    with db.connect() as conn:
        assert conn.execute(select(Job.__table__)).mappings().one() == before
