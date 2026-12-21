from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from uuid import uuid4

import pytest
from tests.loopback_client import TestClient
from sqlalchemy import select

from factory.backend.api.app import create_app
from factory.backend.creative.models import CreativeVersion
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Job
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import plan_script as scripts, social_daily
from factory.backend.workers.context import JobContext
from factory.backend.workers.runner import Worker
from test_creative_library import ROOT, UI, character, plan, studio
from test_social_daily import api_daily, ok

PATH = api_daily("gaming") + "/plan-proposal"
LINES = [dict(scene="Стол", action=a, dialogue=b) for a,b in (
    ("Берёт яблоко", "Пахнет садом."), ("Режет яблоко", "Слышишь хруст?"), ("Кладёт дольку", "Попробуем вместе."))]


@pytest.fixture
def planning(studio, monkeypatch):
    api, engine = studio
    actor, _ = character(api)
    body = {"source":{"mode":"initial", "character_id":actor, "character_version":1}, "instruction":"Зелёное яблоко"}
    calls = []

    class Server:
        def complete(self, system, raw, seed, cancel, *, count):
            assert not cancel.is_set()
            calls.append((count, raw))
            return LINES[:count]

    @contextmanager
    def server(*, cancel):
        yield Server()

    monkeypatch.setattr(scripts.model, "runtime_status", lambda: dict(available=True,reason=None))
    monkeypatch.setattr(scripts.model, "open_server", server)
    monkeypatch.setattr(JobContext, "gpu", lambda self: nullcontext())
    return api, engine, body, calls


def run(settings, engine, job):
    assert Worker(settings, engine, ResourceClass.GPU, max_jobs=1, idle_exit_s=0).run(job_id=job) == 0


def test_new_brief_no_calendar_replay_restart_and_tamper(planning, migrated):
    api, engine, body, calls = planning
    assert api.post(PATH, json=body).status_code == 403
    assert api.post(PATH, json={**body, "endpoint":"remote"}, headers=UI).status_code == 422
    with ThreadPoolExecutor(max_workers=3) as pool:
        ids = list(pool.map(lambda _: ok(api.post(PATH, headers=UI, json=body))["job_id"], range(3)))
    job, = set(ids)
    run(migrated, engine, job)
    with TestClient(create_app(migrated)) as fresh:
        res = ok(fresh.get(PATH, params={"job_id":job}))
        assert res["proposal"]["shots"] == LINES and res["state"] == "COMPLETED"
        assert res["proposal"]["model_sha256"] == scripts.model.MODEL_SHA
        assert ok(fresh.post(PATH, json=body, headers=UI)) == res
        assert fresh.get(PATH.replace("/gaming/", "/food/"), params={"job_id":job}).status_code == 404
        assert "Зелёное" not in fresh.get("/api/queue/jobs").text
    assert len(calls) == 1 and calls[0][0] == 3
    with write_transaction(engine) as conn:
        assert not conn.scalar(select(social_daily.entries.c.id))
        assert not conn.scalar(select(CreativeVersion.document_id).where(CreativeVersion.kind == "plan"))
        conn.execute(Job.__table__.update().where(Job.id==job).values(result={}))
    assert api.get(PATH, params={"job_id":job}).json()["detail"]["code"] == "SCRIPT_RESULT_CHANGED"


def test_revise_exact_shot_only_without_mutating_revision(planning, migrated):
    api, engine, initial, calls = planning
    key = str(uuid4())
    source = plan(initial["source"]["character_id"])
    source["language"] = "ru"
    for number, shot in enumerate(source["shots"],1):
        shot.update(scene_id=str(uuid4()), action=f"Turn {number}")
    v1 = ok(api.put(ROOT+"/plans/"+key+"?expected=0", json=source, headers=UI))
    pin = dict(mode="scene", plan_id=key, plan_version=1,
               plan_sha256=v1["payload"]["sha256"], scene_id=source["shots"][1]["scene_id"])
    body = dict(instruction="Добавь яблоко", source=pin)
    for invalid in [dict(scene_id=str(uuid4())),dict(plan_sha256="0"*64),dict(plan_version=2)]:
        assert api.post(PATH, headers=UI, json={**body,"source":{**pin,**invalid}}).status_code >= 400
    job = ok(api.post(PATH, headers=UI, json=body))["job_id"]
    run(migrated, engine, job)
    result = ok(api.get(PATH, params={"job_id":job}))
    assert result["request"] == body and result["proposal"]["shots"] == LINES[:1]
    assert len(calls) == 1 and '"кадр": 2' in calls[0][1]
    assert "Turn 2" in calls[0][1] and "Turn 1" not in calls[0][1] and "Turn 3" not in calls[0][1]
    assert ok(api.get(ROOT+"/documents/plan/"+key)) == v1
    assert result["source_current"] is True
    queued = ok(api.post(PATH, headers=UI, json={**body, "instruction": "Поверни чашку"}))["job_id"]
    revised = {**source, "goal": "Новая история без яблок"}
    v2 = ok(api.put(ROOT+"/plans/"+key+"?expected=1", json=revised, headers=UI))
    old = ok(api.get(PATH, params={"job_id":job}))
    assert old["proposal"] == result["proposal"] and old["source_current"] is False
    assert ok(api.post(PATH, headers=UI, json=body)) == old
    blocked = api.post(PATH, headers=UI, json={**body, "instruction": "Замени фон"})
    assert blocked.status_code == 409 and blocked.json()["detail"]["code"] == "SCRIPT_SOURCE_SUPERSEDED"
    run(migrated, engine, queued)
    assert len(calls) == 1
    with engine.connect() as conn:
        assert len(conn.scalars(select(Job.id)).all()) == 2
        assert "SCRIPT_SOURCE_SUPERSEDED" in conn.scalar(select(Job.last_error).where(Job.id == queued))
    assert api.put(ROOT+"/plans/"+key+"?expected=1", json=source, headers=UI).status_code == 409
    assert ok(api.get(ROOT+"/documents/plan/"+key)) == v2
    assert ok(api.get(ROOT+"/documents/plan/"+key+"?version=1")) == v1
    with write_transaction(engine) as conn:
        conn.execute(CreativeVersion.__table__.update().where(CreativeVersion.kind=="character")
                     .values(payload={"person":"real"}))
    assert api.get(PATH, params={"job_id":job}).json()["detail"]["code"] == "SCRIPT_FICTIONAL_CHARACTER_REQUIRED"


def test_no_fallback_or_job_if_provider_missing(planning, monkeypatch):
    api, engine, body, calls = planning
    monkeypatch.setattr(scripts.model, "runtime_status", lambda: dict(available=False,reason="SCRIPT_MODEL_MISSING_OR_SIZE"))
    assert not ok(api.get(PATH))["model_available"]
    assert api.post(PATH, headers=UI, json=body).json()["detail"]["code"] == "SCRIPT_MODEL_MISSING_OR_SIZE"
    with engine.connect() as conn:
        assert not conn.scalar(select(Job.id))
    assert not calls


def test_reject_copy_of_another_scene_even_with_new_location_and_punctuation():
    import json
    raw = json.dumps({"сцены": LINES})
    payload = {"request": {"source": {"mode": "scene"}}}
    for previous in LINES:
        duplicate = dict(previous, scene="Сад", dialogue=previous["dialogue"].upper()+"!")
        with pytest.raises(ValueError, match="SCRIPT_REPEATS_STORYBOARD"):
            scripts._validate(payload, [duplicate], raw)
    scripts._validate(payload, [{**LINES[1], "action":"Кладёт дольку на стол"}], raw)

SKILL = api_daily("gaming") + "/scene-skill"
EDITOR = dict(expected=0, purpose="Редактор диалога", instruction="Покажи яблоко крупнее и сократи реплику.")


def test_skill_is_inert_account_scoped_and_versioned(planning):
    api, engine, _, calls = planning
    assert api.get(SKILL).json() is None
    assert api.put(SKILL, json=EDITOR).status_code == 403
    for extra in [dict(tools=["shell"]), dict(context=["keys"]), dict(model_sha256="0"*64),
                  dict(external_budget_micros=1), dict(expected=True), dict(instruction="https://invalid"),
                  dict(instruction="ключ=secret"), dict(purpose="..")]:
        assert api.put(SKILL, headers=UI, json={**EDITOR, **extra}).status_code == 422
    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = list(pool.map(lambda _: ok(api.put(SKILL, headers=UI, json=EDITOR)), range(2)))
    assert a == b == ok(api.get(SKILL)) and a["version"] == 1
    assert a["payload"]["tools"] == [] and a["payload"]["external_budget_micros"] == 0
    assert a["payload"]["model_sha256"] == scripts.model.MODEL_SHA
    assert api.get(SKILL.replace("/gaming/", "/food/")).json() is None
    old = api.put(SKILL, headers=UI, json={**EDITOR, "purpose":"Чужая правка"})
    assert old.status_code == 409
    assert ok(api.put(SKILL, headers=UI, json={**EDITOR,"expected":1})) == a
    assert not calls
    with engine.connect() as conn:
        assert not conn.scalar(select(Job.id))
        assert not conn.scalar(select(social_daily.entries.c.id))


def test_skill_context_fencing_and_superseded_job(planning, migrated):
    api, engine, initial, calls = planning
    doc = ok(api.put(SKILL, headers=UI, json=EDITOR))
    other = ok(api.put(SKILL.replace("/gaming/", "/food/"), headers=UI, json=EDITOR))
    assert doc["id"] != other["id"] and doc["sha256"] == other["sha256"]
    pin = {key:doc[key] for key in ("id", "version", "sha256")}
    key = str(uuid4())
    source = plan(initial["source"]["character_id"])
    source["language"] = "ru"
    for i, shot in enumerate(source["shots"],1):
        shot.update(scene_id=str(uuid4()), action=f"Turn {i}")
    v1 = ok(api.put(ROOT+"/plans/"+key+"?expected=0", json=source, headers=UI))
    target = dict(mode="scene", plan_id=key, plan_version=1,
                  plan_sha256=v1["payload"]["sha256"], scene_id=source["shots"][1]["scene_id"])
    body = dict(instruction=EDITOR["instruction"], source=target, skill=pin)
    for extra in [dict(source=initial["source"]), dict(instruction="Добавь яблоко"),
                  dict(skill={**pin, "id":other["id"]}), dict(skill={**pin, "sha256":"0"*64}),
                  dict(skill={**pin, "version":2}), dict(skill={**pin, "tools":["shell"]})]:
        assert api.post(PATH, headers=UI, json={**body, **extra}).status_code in (409,422)
    job = ok(api.post(PATH, headers=UI, json=body))["job_id"]
    assert ok(api.post(PATH, headers=UI, json=body))["job_id"] == job
    run(migrated, engine, job)
    status = lambda job_id: ok(api.get(PATH, params={"job_id":job_id}))
    done = status(job)
    assert done["source_current"] and done["request"] == body and done["proposal"]["shots"] == LINES[:1]
    assert len(calls) == 1 and calls[0][0] == 1 and body["instruction"] in calls[0][1]
    assert "Turn 2" in calls[0][1] and "Turn 1" not in calls[0][1] and "Turn 3" not in calls[0][1]
    assert "Редактор диалога" not in calls[0][1]
    first = {**target, "scene_id":source["shots"][0]["scene_id"]}
    waiting = ok(api.post(PATH, headers=UI, json={**body, "source":first}))["job_id"]
    assert ok(api.put(SKILL, headers=UI, json={**EDITOR, "expected":1, "purpose":"Короткие фразы"}))["version"] == 2
    run(migrated, engine, waiting)
    assert len(calls) == 1 and status(waiting)["error_code"] == "SCRIPT_SOURCE_SUPERSEDED"
    assert status(job) == {**done, "source_current":False}
    third = {**target, "scene_id":source["shots"][2]["scene_id"]}
    assert api.post(PATH, headers=UI, json={**body, "source":third}).status_code == 409
    assert ok(api.get(ROOT+"/documents/plan/"+key)) == v1
