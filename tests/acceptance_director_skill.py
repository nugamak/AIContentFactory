"""Explicit compatibility test on the integrator's scene-skill/1 stack only."""
from uuid import uuid4

import pytest
from sqlalchemy import select

pytest.importorskip("factory.backend.services.scene_skill")
from factory.backend.database.models import Job
from test_oss_director_cards import cards, example
from test_plan_script import LINES, PATH, ROOT, SKILL, UI, ok, plan, planning, run, studio


def test_repair_card_to_pinned_scene_only(planning, migrated):
    api, engine, initial, calls = planning
    card = cards.repair_instruction("ru", example("repair", "ru"))
    saved = ok(api.put(SKILL, headers=UI, json={**card, "expected": 0}))
    assert ok(api.get(SKILL)) == saved
    assert saved["payload"]["tools"] == [] and saved["payload"]["instruction"] == card["instruction"]
    assert saved["payload"]["external_budget_micros"] == 0
    assert api.get(SKILL.replace("/gaming/", "/food/")).json() is None
    with engine.connect() as conn:
        assert not conn.scalar(select(Job.id))
    body = plan(initial["source"]["character_id"])
    body["language"] = "ru"
    for i, shot in enumerate(body["shots"], 1):
        shot.update(scene_id=str(uuid4()), action=f"Turn {i}")
    key = str(uuid4())
    path = ROOT + "/plans/" + key
    original = ok(api.put(path + "?expected=0", headers=UI, json=body))
    pin = {k: saved[k] for k in ("id", "version", "sha256")}
    source = dict(mode="scene", plan_id=key, plan_version=1, plan_sha256=original["payload"]["sha256"],
                  scene_id=body["shots"][1]["scene_id"])
    request = dict(instruction=card["instruction"], source=source, skill=pin)
    job = ok(api.post(PATH, headers=UI, json=request))["job_id"]
    assert ok(api.post(PATH, headers=UI, json=request))["job_id"] == job
    run(migrated, engine, job)
    status = ok(api.get(PATH, params={"job_id": job}))
    assert status["request"] == request and status["proposal"]["shots"] == LINES[:1]
    assert len(calls) == 1 and card["instruction"] in calls[0][1]
    assert "Turn 2" in calls[0][1] and "Turn 1" not in calls[0][1] and "Turn 3" not in calls[0][1]
    assert ok(api.get(ROOT + "/documents/plan/" + key)) == original
    assert ok(api.get(ROOT + "/documents/plan/" + key + "?version=1")) == original
    print("Scene skill", saved["sha256"], "plan", source["plan_sha256"], "job", job)
