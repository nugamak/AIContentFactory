"""An explicitly launched Studio graph owns one existing Daily slot and one parent."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select

from factory.backend.database.models import Job
from factory.backend.jobs.queue import JobQueue
from factory.backend.review.service import ReviewError
from factory.backend.services import daily_episode, story_workflow, studio_episode
from factory.backend.workers.context import ResourceUnavailable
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



def test_scheduled_graph_claims_one_slot_and_resumes_after_restart(studio, monkeypatch):
    api, db = studio
    body = draft(api)
    v1 = ok(api.post(API, headers=UI, json=body))
    data = {**start(v1), "local_time": "10:10"}
    due = studio_episode.daily.scheduled_utc(f"{v1['day']}T10:10", v1["timezone"])
    now = due - timedelta(minutes=5)
    monkeypatch.setattr(studio_episode.daily, "utcnow", lambda: now)
    monkeypatch.setattr(studio_episode, "_local", lambda s, v: object.__setattr__(s, "desktop_cycle_sha", "a" * 64))

    def schedule(**updates):
        return api.post(API + "/schedule", headers=UI, json={**data, **updates})

    other = API.replace("gaming", "food")
    assert api.post(other + "/schedule", headers=UI, json=data).status_code == 404
    assert post(api, data).status_code == 422  # the immediate endpoint must not silently run it
    for changes in ({"rights_confirmed": False}, {"confirmed": False}, {"max_external_cost_usd_micros": 1},
                    {"local_time": "24:00"}, {"local_time": "10:04"}, {"local_time": "10:05"}):
        assert schedule(**changes).status_code == 422
    with db.connect() as conn:
        assert not conn.scalar(select(Job.id))
    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.map(lambda _: ok(schedule()), range(2))
    assert a == b
    key = a["job_id"]
    assert schedule(local_time="10:11").status_code == 409
    assert post(api, start(v1)).status_code == 409
    body["graph"]["nodes"][0]["note"] = "Новая тема"
    body.update(expected_version=1)
    body["graph"]["revision"] = 2
    v2 = ok(api.post(API, headers=UI, json=body))
    assert schedule(pin=start(v2)["pin"]).status_code == 409
    assert api.get(other + "/run", params=data["pin"]).status_code == 404
    trace = ok(api.get(API + "/run", params=data["pin"]))
    assert trace["job_id"] == key and trace["awaiting_time"] and trace["local_time"] == "10:10"
    assert trace["scheduled_at"] == due.isoformat() and trace["attempts"] == 0
    assert not trace["children"] and not trace["review"] and trace["state"] == "QUEUED"
    with db.connect() as conn:
        parent = conn.execute(select(Job.payload, Job.next_attempt_at)).one()
        assert parent.next_attempt_at == due and parent.payload["brief"]["topic"] == TOPIC
        assert parent.payload["brief"]["studio_episode"] == data["pin"]
        assert studio_episode.daily._entry(conn, v1["account_id"], a["entry_id"])["scheduled_at"] == due
    assert not JobQueue(db).lease("early", "CPU", now=due - timedelta(microseconds=1), job_id=key)
    # A new worker sees the same durable row at the exact boundary.
    db.dispose()
    now = due
    lease = JobQueue(db).lease("fresh", "CPU", now=now)
    assert lease and lease.job_id == key and not JobQueue(db).lease("other", "CPU", now=now)
    ctx = SimpleNamespace(lease=lease, payload=parent.payload,
                          settings=SimpleNamespace(gpu_enabled=True, desktop_cycle_sha="a" * 64))
    with db.begin() as conn:
        now = due - timedelta(seconds=1)
        with pytest.raises(ResourceUnavailable):
            studio_episode.fence(conn, ctx)
        now = due
        studio_episode.fence(conn, ctx)
        now += timedelta(hours=6, seconds=1)
        with pytest.raises(ReviewError) as expired:
            studio_episode.fence(conn, ctx)
        assert expired.value.code == "DAILY_SLOT_EXPIRED"
        conn.execute(Job.__table__.update().where(Job.id == key).values(result={"phase": "SCRIPT"}))
        studio_episode.fence(conn, ctx)
    monkeypatch.setattr(studio_episode, "_local", lambda *_: pytest.fail("lost response must replay"))
    assert ok(schedule()) == a
    assert not ok(api.get(API + "/run", params=data["pin"]))["awaiting_time"]


@pytest.mark.parametrize("day", ["2026-03-29", "2026-10-25"])
def test_episode_schedule_rejects_dst_gap_and_fold(day):
    with pytest.raises(ReviewError) as error:
        studio_episode._instant({"day": day, "timezone": "Europe/Berlin"}, "02:30")
    assert error.value.code == "SOCIAL_DST_TIME_AMBIGUOUS_OR_MISSING"
