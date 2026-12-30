"""Skills are inert. Inspect a single current scene without granting access to the script."""
from dataclasses import replace
from uuid import uuid4

import pytest
from sqlalchemy import event, select, update

from factory.backend.core.ids import canonical_json, hash_payload
from factory.backend.creative.models import CreativeVersion
from factory.backend.services import tool_gateway as tools
from test_creative_library import ROOT, UI, character, plan, studio  # noqa: F401
from test_plan_script import EDITOR, SKILL
from test_social_daily import ok
from test_studio_episode import API, TOPIC, draft, start
from test_studio_tool_gateway import denied, gateway, grant

NAME = tools.INSPECT_SKILL


def reader(db, slug="gaming"):
    gw = gateway(db, slug)
    return replace(gw, permission="READ", approved_sha256=gw.manifest(NAME)["sha256"])


def prepare(api, *, ambiguous=False):
    episode = draft(api)
    actor, _ = character(api, avatar_voice="piper-denis-ru/1")
    body = plan(actor)
    body.update(language="ru", profile="structured_previs", director={"strength": "strong"})
    scene = f"legacy:{episode['plan_id']}:2:1" if ambiguous else str(uuid4())
    body["shots"][1].update(scene_id=scene, director={"axis": "left", "move_cue": "Private cue"})
    frozen = ok(api.put(f"{ROOT}/plans/{episode['plan_id']}?expected=1", headers=UI, json=body))
    episode.update(plan_version=2, plan_sha256=frozen["payload"]["sha256"])
    saved = ok(api.post(API, headers=UI, json=episode))
    skill = ok(api.put(SKILL, headers=UI, json=EDITOR))
    args = {"episode": start(saved)["pin"], "skill": start(skill)["pin"], "scene_id": scene}
    return args, episode, body


def unavailable(gw, args):
    denied(gw, args, "TOOL_REVISION_UNAVAILABLE", NAME)


def test_separate_scope_and_selected_director_context(studio, monkeypatch):
    api, db = studio
    args, episode, _ = prepare(api)
    gw = reader(db)
    manifest = gw.manifest(NAME)
    assert manifest["tool"]["parameters"]["additionalProperties"] is False
    assert manifest["sha256"] != gw.manifest()["sha256"]
    denied(gateway(db), args, "TOOL_ACCESS_DENIED", NAME)
    denied(grant(gateway(db)), args, "TOOL_MANIFEST_CHANGED", NAME)
    denied(gw, args["episode"], "TOOL_MANIFEST_CHANGED")
    for changes in ({"plan": args["episode"]}, {"instruction": EDITOR["instruction"]},
                    {"permission": "READ"}, {"scene_id": "https://example.invalid"},
                    {"skill": {**args["skill"], "tools": []}}, {"skill": {**args["skill"], "version": True}}):
        denied(gw, {**args, **changes}, "TOOL_ARGUMENTS_INVALID", NAME)
    queries = []
    event.listen(db, "before_cursor_execute", lambda conn, cur, sql, *rest: queries.append(sql.split()[0]))
    monkeypatch.setattr(tools.plan_script, "_runtime", lambda _: pytest.fail("No model access"))
    result = gw.call(NAME, args)
    assert result == {
        "episode": args["episode"], "skill": args["skill"], "shot": 2, "cue_groups": ["camera"],
        "plan": {"id": episode["plan_id"], "version": 2, "sha256": episode["plan_sha256"]},
        "skill_type": "scene-skill/1", "fields": ["scene", "action", "dialogue"],
        "model_sha256": tools.plan_script.model.MODEL_SHA, "external_budget_micros": 0, "tool_count": 0,
    }
    text = canonical_json(result)
    assert all(value not in text for value in (TOPIC, EDITOR["purpose"], EDITOR["instruction"], "Private cue"))
    legacy = {**args, "scene_id": f"legacy:{episode['plan_id']}:2:1"}
    assert gw.call(NAME, legacy) == {**result, "shot": 1, "cue_groups": []}
    unavailable(gw, {**args, "scene_id": f"legacy:{episode['plan_id']}:1:1"})
    unavailable(gw, {**args, "scene_id": str(uuid4())})
    assert queries and set(queries) <= {"BEGIN", "SELECT"}


def test_skill_and_plan_must_be_current_and_owned(studio):
    api, db = studio
    args, episode, board = prepare(api)
    gw = reader(db)
    other = ok(api.put(SKILL.replace("/gaming/", "/food/"), headers=UI, json=EDITOR))
    assert other["sha256"] == args["skill"]["sha256"]
    unavailable(gw, {**args, "skill": start(other)["pin"]})
    unavailable(reader(db, "food"), args)
    updated = ok(api.put(SKILL, headers=UI, json={**EDITOR, "purpose": "Короткие фразы", "expected": 1}))
    unavailable(gw, args)
    args["skill"] = start(updated)["pin"]
    assert gw.call(NAME, args)["skill"]["version"] == 2
    board["goal"] = "Different context"
    ok(api.put(f"{ROOT}/plans/{episode['plan_id']}?expected=2", headers=UI, json=board))
    unavailable(gw, args)
    assert grant(gateway(db)).call(tools.INSPECT, args["episode"])["plan"]["version"] == 2


def test_reject_ambiguous_scene_or_superseded_episode(studio):
    api, db = studio
    args, episode, _ = prepare(api, ambiguous=True)
    gw = reader(db)
    unavailable(gw, args)
    args["scene_id"] = f"legacy:{episode['plan_id']}:2:3"
    assert gw.call(NAME, args)["shot"] == 3
    episode["expected_version"] = 1
    episode["graph"]["revision"] = 2
    ok(api.post(API, headers=UI, json=episode))
    unavailable(gw, args)


def test_strict_skill_identity_even_when_stored_hash_is_recomputed(studio):
    api, db = studio
    args, _, _ = prepare(api)
    gw = reader(db)
    version = CreativeVersion
    where = (version.account_id == gw.account_id, version.kind == "scene_skill")
    with db.connect() as conn:
        original = conn.scalar(select(version.payload).where(*where))
    for changes in ({"schema": "other"}, {"tools": ["run"]}, {"external_budget_micros": 1},
                    {"external_budget_micros": False}, {"external_budget_micros": 0.0},
                    {"output": ["secret"]}, {"model_sha256": "e" * 64}, {"context": ["all_scenes"]}):
        payload = {**original, **changes}
        digest = hash_payload(payload)
        with db.begin() as conn:
            conn.execute(update(version).where(*where).values(payload=payload, digest=digest))
        unavailable(gw, {**args, "skill": {**args["skill"], "sha256": digest}})


def test_current_actor_is_checked_against_frozen_plan(studio):
    api, db = studio
    args, _, board = prepare(api)
    gw = reader(db)
    assert gw.call(NAME, args)["shot"] == 2
    # A synthetic classification change in Creative Library must stop editing even with consent.
    person = board["character"]["id"]
    consent = str(uuid4())
    ok(api.put(f"{ROOT}/consents/{consent}?expected=0", headers=UI, json={
        "subject": person, "status": "ACTIVE", "evidence": "Synthetic test fixture"}))
    ok(api.put(f"{ROOT}/characters/{person}?expected=1", headers=UI, json={
        "name": "Synthetic", "person": "real", "consent": consent, "traits": {}}))
    unavailable(gw, args)
    assert grant(gateway(db)).call(tools.INSPECT, args["episode"])["pin"] == args["episode"]
