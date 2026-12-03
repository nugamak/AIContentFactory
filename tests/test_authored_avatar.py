from uuid import uuid4

import pytest
from sqlalchemy import select

from factory.backend.avatar import authored_rigs, service
from factory.backend.database.models import Job
from test_avatar_studio import AVATAR, ROOT, UI, body, ready, start, studio  # noqa: F401


def test_character_version_controls_the_rig_and_preserves_old_take(ready):
    api, engine, _ = ready
    original = body(api)
    mira = start(api, original)
    key = original["character_id"]
    bible = {"name": "Tavi", "person": "fictional", "traits": {"iris_pattern": "amber lenses"}, "avatar_rig": "tavi/1"}
    assert api.put(f"{ROOT}/characters/{key}?expected=1", headers=UI, json=bible).status_code == 200
    updated = {**original, "character_version": 2}
    tavi = start(api, updated)
    assert tavi["job_id"] != mira["job_id"]
    assert start(api, original) == {**mira, "replayed": True}
    assert start(api, updated) == {**tavi, "replayed": True}
    with engine.connect() as conn:
        old = conn.scalar(select(Job.payload).where(Job.id == mira["job_id"]))
        new = conn.scalar(select(Job.payload).where(Job.id == tavi["job_id"]))
        assert old["rig"] == "mira/1" and "map_sha256" not in old
        assert new["rig"] == "tavi/1" and new["character_sha256"] != old["character_sha256"]
        assert new["rig_sha256"] == authored_rigs.GEOMETRY_SHA and new["map_sha256"] == authored_rigs.MAPPING_SHA
        assert service._validate_recipe(conn, new, new["account"])
        with pytest.raises(service.AvatarError, match="AVATAR_EXECUTION_CHANGED"):
            service._validate_recipe(conn, {**new, "map_sha256": "0"*64}, new["account"])
    assert api.post(AVATAR + "/jobs", headers=UI, json={**original, "rig": "tavi/1"}).status_code == 422
    assert api.put(f"{ROOT}/characters/{uuid4()}?expected=0", headers=UI,
                   json={**bible, "person": "real"}).status_code == 422
    assert api.put(f"{ROOT}/characters/{uuid4()}?expected=0", headers=UI,
                   json={**bible, "avatar_rig": "tavi/2"}).status_code == 422


def test_authored_assets_fail_closed_if_the_pinned_map_changes(monkeypatch):
    geometry, mapping = authored_rigs.tavi_assets()
    assert geometry["id"] == mapping["id"] == "tavi/1"
    assert {"jawOpen", "mouthClose", "eyeBlinkLeft", "eyeBlinkRight"} <= mapping["channels"].keys()
    monkeypatch.setattr(authored_rigs, "MAPPING_SHA", "0"*64)
    with pytest.raises(ValueError, match="AVATAR_RIG_CHANGED"):
        authored_rigs.tavi_assets()
