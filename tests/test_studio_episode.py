"""An explicitly launched Studio graph owns one existing Daily slot and one parent."""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import select

from factory.backend.database.models import Job
from factory.backend.services import daily_episode, story_workflow, studio_episode
from test_creative_library import ROOT, UI, character, plan, studio  # noqa: F401
from test_social_daily import ok

API = "/api/accounts/gaming/social/daily/story-workflow/graphs"
TOPIC = "Воздушный шар над рекой"


def draft(api):
    actor, _ = character(api, avatar_voice="piper-denis-ru/1")
    key = str(uuid4())
    ok(api.put(f"{ROOT}/plans/{key}?expected=0", headers=UI, json={**plan(actor), "language": "ru"}))
    history = ok(api.get(API))
    assert history["versions"] == [] and history["plans"][0]["id"] == key
    steps = [{"id": str(uuid4()), "kind": k, "setting": {"script": "2", "video": "1"}.get(k, ""),
              "note": TOPIC if k == "idea" else "", "position": {"x": i * 240, "y": 123}}
             for i, k in enumerate(story_workflow.LANE)]
    edges = [{"source": a["id"], "target": b["id"]} for a, b in zip(steps, steps[1:])]
    return {"graph": {"flow_id": str(uuid4()), "revision": 1, "nodes": steps, "edges": edges, "group": []},
            "day": "2026-12-21", "timezone": history["timezone"], "confirmed": True,
            "profile_version": 0, "plan_id": key, "plan_sha256": history["plans"][0]["sha256"],
            "plan_version": 1, "expected_version": 0, "max_external_cost_usd_micros": 0}


def start(row):
    return {"pin": {k: row[k] for k in ("id", "version", "sha256")}, "confirmed": True,
            "rights_confirmed": True, "max_external_cost_usd_micros": 0}


def post(api, data):
    return api.post(API + "/run", headers=UI, json=data)


def test_pinned_episode_replay_and_account_scope(studio, monkeypatch):
    api, db = studio
    body = draft(api)
    v1 = ok(api.post(API, headers=UI, json=body))
    assert ok(api.post(API, headers=UI, json=body)) == v1
    data = start(v1)
    body["graph"]["nodes"][0]["note"] = "Лиса в снегу"
    body["expected_version"] = 1
    body["graph"]["revision"] = 2
    v2 = ok(api.post(API, headers=UI, json=body))
    assert v1["topic"] == TOPIC and v2["version"] == 2 and v1["sha256"] != v2["sha256"]
    assert ok(api.get(API + "/run", params=data["pin"]))["state"] == "NOT_STARTED"
    assert api.get(API.replace("gaming", "food") + "/run", params=data["pin"]).status_code == 404
    assert api.post(API.replace("gaming", "food") + "/run", headers=UI, json=data).status_code == 404
    assert post(api, {**data, "rights_confirmed": False}).status_code == 422
    assert post(api, {**data, "max_external_cost_usd_micros": 1}).status_code == 422
    assert post(api, {**data, "pin": {**data["pin"], "sha256": v2["sha256"]}}).status_code == 409
    assert post(api, data).status_code == 409  # no local model cycle configured
    with db.connect() as conn:
        assert not conn.scalar(select(Job.id))
    monkeypatch.setattr(studio_episode, "_local", lambda s, v: object.__setattr__(s, "desktop_cycle_sha", "a" * 64))
    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.map(lambda _: ok(post(api, data)), range(2))
    assert a == b
    assert post(api, start(v2)).status_code == 409
    trace = ok(api.get(API + "/run", params=data["pin"]))
    assert trace["job_id"] == a["job_id"] and trace["entry_id"] == a["entry_id"]
    assert trace["attempts"] == 0 and not trace["children"] and not trace["review"]
    monkeypatch.setattr(studio_episode, "_local", lambda *_: pytest.fail("must not recheck for a replay"))
    assert ok(post(api, data)) == a
    with db.connect() as conn:
        parent = conn.execute(select(Job.payload, Job.stage)).one()
        assert parent.stage == daily_episode.STAGE and parent.payload["brief"]["studio_episode"] == data["pin"]
        assert parent.payload["brief"]["topic"] == TOPIC
        assert parent.payload["cycle_sha256"] == "a" * 64
        assert parent.payload["studio_grant"]["external_cost_micros"] == 0


def test_episode_graph_rejects_rewiring_hidden_settings_and_stale_template(studio):
    api, _ = studio
    body = draft(api)
    assert api.post(API, headers=UI, json={**body, "plan_sha256": "b" * 64}).status_code == 409
    g = body["graph"]
    assert api.post(API, headers=UI, json={**body, "graph": {**g, "edges": g["edges"][:1] * 6}}).status_code == 422
    for target, key, value in [(0, "note", ""), (1, "setting", "1"), (3, "setting", "2"),
                               (6, "note", "Publish"), (5, "setting", "1")]:
        original = g["nodes"][target][key]
        g["nodes"][target][key] = value
        assert api.post(API, headers=UI, json=body).status_code == 422
        g["nodes"][target][key] = original
    assert ok(api.get(API))["versions"] == []
