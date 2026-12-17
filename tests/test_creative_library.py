import asyncio
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from tests.loopback_client import TestClient
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, update

from factory.backend.api.app import create_app
from factory.backend.core.ids import hash_payload
from factory.backend.creative.models import CreativeReference, CreativeVersion
from factory.backend.database.base import make_engine, make_session_factory
from factory.backend.database.models import Account
from factory.backend.services.config_service import seed_from_files

UI = {"X-Factory-Request":"1"}
ROOT = "/api/accounts/gaming/creative-library"
OTHER = ROOT.replace("gaming","food")


@pytest.fixture
def studio(migrated):
    engine=make_engine(migrated.db_url)
    with make_session_factory(engine).begin() as session:
        seed_from_files(session,migrated.configs_dir)
    with TestClient(create_app(migrated)) as client:
        yield client,engine
    engine.dispose()


def character(api, person="fictional", **changes):
    key=str(uuid4())
    data={"name":"Aria","person":person,"traits":{"iris_pattern":"UNKNOWN","scars":"left temple"},**changes}
    reply=api.put(f"{ROOT}/characters/{key}?expected=0",headers=UI,json=data)
    assert reply.status_code==200,reply.text
    return key,data


def plan(key):
    shot={"recipe":"recipe.video_shot","scene":"Studio","action":"Turn","duration":5,
          "camera":"camera.dolly_in","light":"light.soft_window","style":"style.natural_documentary"}
    return {"name":"Studio sequence","goal":"Show the mechanism","character":{"id":key,"version":1},
            "ratio":"9:16","language":"en","profile":"ark25","shots":[dict(shot) for _ in range(3)]}


def test_stage_constraints_and_legacy_digest(studio):
    api, _ = studio
    actor, _ = character(api)
    body = plan(actor)
    preview = lambda: api.post(ROOT + "/preview", headers=UI, json=body)
    original = preview().json()
    body["shots"][0]["stage"] = None
    assert preview().json() == original
    stage = {"primary": {"x": -1, "z": 0}, "prop": {"x": 1, "z": 0}, "prop_name": "Lamp",
             "camera": {"x": 1, "z": 0}, "focus": "prop"}
    body["shots"][0]["stage"] = stage
    assert 400 <= preview().status_code < 500
    stage["focus"] = "secondary"
    assert 400 <= preview().status_code < 500
    stage["secondary"] = {"x": -2, "z": 2}
    assert 400 <= preview().status_code < 500
    del stage["secondary"]
    stage["focus"] = "primary"
    stage["camera"]["z"] = 5
    assert preview().status_code == 422


def test_read_only_catalog_and_account_bounds(studio):
    api,engine=studio
    data=api.get(ROOT).json()
    assert len(data["cards"])==len({c["id"] for c in data["cards"]})
    with make_session_factory(engine)() as s:
        assert s.scalar(select(func.count()).select_from(CreativeVersion))==0
    key,_=character(api)
    assert not api.get(OTHER).json()["documents"]
    assert api.get(f"{OTHER}/documents/character/{key}").status_code==404
    assert api.post(OTHER+"/preview",headers=UI,json=plan(key)).status_code==404
    assert api.post(ROOT+"/preview",json=plan(key)).status_code==403


def test_immutable_characters_and_frozen_shots(studio):
    api,_=studio
    key,data=character(api)
    body=plan(key)
    response=api.post(ROOT+"/preview",json=body,headers=UI)
    assert response.status_code==200,response.text
    compiled=response.json()
    assert hash_payload(compiled["document"])==compiled["sha256"]
    assert compiled["document"]["duration_s"]==15
    assert not compiled["document"]["external_calls"] and not compiled["document"]["publication_authorized"]
    assert api.post(ROOT+"/preview",json=body,headers=UI).content==response.content
    pid=str(uuid4())
    frozen=api.put(f"{ROOT}/plans/{pid}?expected=0",json=body,headers=UI).json()
    body["shots"][0].update(camera="camera.static",outfit="Green")
    assert api.post(ROOT+"/preview",json=body,headers=UI).json()["sha256"]!=compiled["sha256"]
    assert api.get(f"{ROOT}/documents/character/{key}").json()["version"]==1
    data["traits"]["scars"]="UNKNOWN"
    assert api.put(f"{ROOT}/characters/{key}?expected=1",json=data,headers=UI).json()["version"]==2
    data["traits"]["scars"]="conflicting edit"
    assert api.put(f"{ROOT}/characters/{key}?expected=1",json=data,headers=UI).status_code==409
    original=api.get(f"{ROOT}/documents/plan/{pid}?version=1").json()
    assert original==frozen and original["payload"]["document"]["character"]["payload"]["traits"]["scars"]=="left temple"


@pytest.mark.parametrize("rebind", [False, True], ids=["stable-account", "slug-reassigned"])
def test_preference_commit_during_reference_stream_keeps_account_binding(studio, rebind):
    api, engine = studio
    url = ROOT + "/references?media=image&rights=OWN"
    picture = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + bytes(30)

    async def upload():
        async with AsyncClient(transport=ASGITransport(app=api.app), base_url=str(api.base_url),
                               headers=UI) as client:
            async def parts():
                yield picture[:12]
                # A second request commits after the account lookup but before the last bytes arrive.
                changed = await client.put("/api/ui/preferences", json={"language": "en"})
                assert changed.status_code == 200
                if rebind:
                    with engine.begin() as conn:
                        conn.execute(update(Account).where(Account.slug == "gaming").values(slug="moved"))
                        conn.execute(update(Account).where(Account.slug == "food").values(slug="gaming"))
                yield picture[12:]

            return await client.post(url, content=parts())

    saved = asyncio.run(upload())
    assert api.get("/api/ui/preferences").json()["language"] == "en"
    if rebind:
        assert saved.status_code == 409
        assert saved.json()["detail"]["code"] == "REFERENCE_SAVE_CONFLICT"
    else:
        assert saved.status_code == 200, saved.text
        assert api.post(url, headers=UI, content=picture).json() == saved.json()
    with engine.connect() as conn:
        assert conn.scalars(select(CreativeReference.data)).all() == ([] if rebind else [picture])


def test_upload_still_enforces_size_media_and_rights(studio):
    api, engine = studio
    url = ROOT + "/references?media=image&rights="
    assert api.post(url+"OWN", headers=UI, content=bytes(4*1024*1024+1)).status_code == 413
    assert api.post(url+"OWN", headers=UI, content=b"RIFF1234WAVE").status_code == 422
    assert api.post(url+"OTHER", headers=UI, content=b"\xff\xd8\xff").status_code == 422
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(CreativeReference)) == 0


def test_subject_scoped_revocable_consent_and_media(studio):
    api,_=studio
    key,consent,foreign=map(str,[uuid4(),uuid4(),uuid4()])
    picture=b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"+bytes(30)
    ref=api.post(ROOT+"/references?media=image&rights=OWN",content=picture,headers=UI)
    assert ref.status_code==200
    binding={"role":"front","digest":ref.json()["digest"],"rights":"OWN","evidence":"Local test fixture"}
    data={"name":"Test","traits":{"pores":"UNKNOWN"},"person":"real","consent":consent,"references":[binding]}
    save=lambda root,k:api.put(f"{root}/characters/{k}?expected=0",json=data,headers=UI)
    assert save(ROOT,key).status_code==422
    grant={"evidence":"Owner-approved local planning","subject":key,"status":"ACTIVE"}
    assert api.put(f"{ROOT}/consents/{consent}?expected=0",json=grant,headers=UI).status_code==200
    assert save(ROOT,foreign).status_code==422
    assert save(ROOT,key).status_code==200
    assert save(OTHER,key).status_code==422
    compiled=api.post(ROOT+"/preview",json=plan(key),headers=UI).json()["document"]
    assert "PORTRAIT_PROVIDER_AUTHORIZATION_REQUIRED" in compiled["shots"][0]["warnings"]
    grant["status"]="REVOKED"
    assert api.put(f"{ROOT}/consents/{consent}?expected=1",json=grant,headers=UI).status_code==200
    assert api.post(ROOT+"/preview",json=plan(key),headers=UI).status_code==422
    data.update(person="fictional",consent=None)
    assert save(OTHER,key).json()["detail"]["code"]=="REFERENCE_NOT_IN_ACCOUNT"


def test_each_recipe_both_languages_profiles_and_modes(studio):
    api,_=studio
    key,_=character(api)
    body=plan(key)
    for locale in ("ru","en"):
        body["language"]=locale
        for card in api.get(ROOT).json()["cards"]:
            if card["kind"]!="recipe":continue
            body["shots"][0]["recipe"]=card["id"]
            response=api.post(ROOT+"/preview",json=body,headers=UI)
            assert response.status_code==200,(card["id"],response.text)
            assert "{{" not in response.json()["document"]["shots"][0]["prompt"]
    body.update(profile="ark25flash",resolution="4K")
    body["shots"][0].update(recipe="recipe.first_last",duration=31)
    row=api.post(ROOT+"/preview",headers=UI,json=body).json()["document"]["shots"][0]
    assert {"RESOLUTION_UNSUPPORTED","DURATION_UNSUPPORTED","ADAPTIVE_RATIO_REQUIRED","FRAME_BINDINGS_REQUIRED"}<=set(row["warnings"])
    body.update(profile="ark20",resolution="1080p")
    body["shots"][0].update(recipe="recipe.extend",duration=16)
    row=api.post(ROOT+"/preview",headers=UI,json=body).json()["document"]["shots"][0]
    assert {"DURATION_UNSUPPORTED","MODE_UNVERIFIED","VIDEO_REFERENCE_REQUIRED"}<=set(row["warnings"])
    body["shots"][0]["camera"]="style.cinema"
    assert api.post(ROOT+"/preview",json=body,headers=UI).status_code==422


def test_expired_portrait_consent_blocks_fictional_character_and_preview(studio):
    client, _ = studio
    person, consent = str(uuid4()), str(uuid4())
    data = b"\xff\xd8\xff" + b"local synthetic fixture"
    ref = client.post(ROOT+"/references?media=image&rights=OWN", headers=UI, content=data)
    assert ref.status_code == 200
    body = {"name":"Fictional portrayal", "person":"fictional", "traits":{}, "consent":consent,
            "references":[{"role":"front","digest":ref.json()["digest"],"rights":"OWN",
                           "evidence":"Test owner","depicts_real_person":True}]}
    def grant(expected, days):
        expiry = datetime.now(timezone.utc) + timedelta(days=days)
        response = client.put(f"{ROOT}/consents/{consent}?expected={expected}", headers=UI,
                              json={"subject":person,"status":"ACTIVE","evidence":"Test only","expires_at":expiry.isoformat()})
        assert response.status_code == 200
    grant(0,-1)
    assert client.put(f"{ROOT}/characters/{person}?expected=0",json=body,headers=UI).json()["detail"]["code"]=="LOCAL_CONSENT_EXPIRED"
    grant(1,1)
    assert client.put(f"{ROOT}/characters/{person}?expected=0",json=body,headers=UI).status_code==200
    draft=plan(person)
    draft["profile"]="structured_previs"
    draft["shots"][0].update(lens_mm=85, start_pose="Seated", end_state="Standing", easing="Ease out")
    compiled=client.post(ROOT+"/preview",json=draft,headers=UI).json()["document"]
    camera=compiled["shots"][0]["camera_plan"]
    assert (camera["lens_mm"],camera["start_pose"],camera["end_pose"],camera["easing"])==(85,"Seated","Standing","Ease out")
    grant(2,-1)
    assert client.post(ROOT+"/preview",json=draft,headers=UI).json()["detail"]["code"]=="LOCAL_CONSENT_EXPIRED"

def test_director_opt_in_preserves_legacy_document_and_digest(studio):
    api, _ = studio
    key, _ = character(api)
    body = plan(key)
    legacy = api.post(ROOT + "/preview", headers=UI, json=body).json()
    assert "director" not in legacy["document"]["plan"]
    assert all("director" not in shot for shot in legacy["document"]["plan"]["shots"])
    body["director"] = None
    body["shots"][0]["director"] = {"move_cue": "Mira turns"}
    assert api.post(ROOT + "/preview", headers=UI, json=body).json() == legacy
    body["director"] = {"enabled": False, "strength": "strong"}
    suspended = api.post(ROOT + "/preview", headers=UI, json=body).json()["document"]
    assert suspended["plan"]["shots"][0]["director"]["move_cue"] == "Mira turns"
    assert suspended["plan"]["director"]["strength"] == "strong"
    assert suspended["shots"] == legacy["document"]["shots"]


def test_director_resolves_continuity_without_changing_pins_or_shot_times(studio):
    api, _ = studio
    key, _ = character(api)
    body = plan(key)
    body.update(profile="structured_previs", director={"strength": "strong"})
    body["shots"][0].update(dialogue="Look at this", director={
        "axis": "left", "light_source": "desk lamp", "light_side": "right",
        "world_anchor": "window", "move_cue": "Mira opens the case", "focal_subject": "case",
        "animate_performance": True, "hold_after_line": True,
    })
    body["shots"][1]["director"] = {
        "continues_scene": True, "axis": "right",
        "light_source": "ceiling light", "light_side": "left", "world_anchor": "door",
    }
    body["shots"][2]["director"] = {"continues_scene": True, "axis": "reestablish_right"}
    result = api.post(ROOT + "/preview", headers=UI, json=body)
    assert result.status_code == 200, result.text
    data = result.json()["document"]
    first, second, third = data["shots"]
    assert set(first["director"]["cues"]) == {"camera", "frame", "light", "performance", "edit", "world"}
    assert all(cue.startswith("Prioritize in this shot") for cue in first["director"]["cues"].values())
    assert set(second["warnings"]) >= {"DIRECTOR_AXIS_CONFLICT", "DIRECTOR_LIGHT_CONFLICT", "DIRECTOR_WORLD_CONFLICT"}
    assert "left of the action axis" in second["prompt"] and "right of the action axis" not in second["prompt"]
    assert "desk lamp on the right" in second["prompt"] and "ceiling light" not in second["prompt"]
    assert "Use window" in second["prompt"] and "Use door" not in second["prompt"]
    assert "neutral angle" in third["prompt"] and "right of the action axis" in third["prompt"]
    assert data["plan"]["character"] == {"id": key, "version": 1}
    assert data["character"]["payload"]["traits"]["scars"] == "left temple"
    assert [(shot["start_s"], shot["end_s"]) for shot in data["shots"]] == [(0, 5), (5, 10), (10, 15)]
    assert not data["external_calls"] and not data["publication_authorized"]
    assert result.content == api.post(ROOT + "/preview", headers=UI, json=body).content
    plan_id = str(uuid4())
    frozen = api.put(f"{ROOT}/plans/{plan_id}?expected=0", headers=UI, json=body)
    assert frozen.status_code == 200, frozen.text
    assert frozen.json()["payload"] == result.json()
    assert api.get(f"{ROOT}/documents/plan/{plan_id}?version=1").json() == frozen.json()


def test_director_profiles_and_explicit_scene_boundaries(studio):
    api, _ = studio
    key, _ = character(api)
    body = plan(key)
    body.update(language="ru", director={"disabled": ["frame"]})
    body["shots"][0].update(
        camera="camera.static", director={
            "axis": "left", "focal_subject": "книга", "move_cue": "взмах",
            "world_anchor": "шкаф", "animate_performance": True,
        },
    )
    body["shots"][1].update(scene="Hall", director={"continues_scene": True, "axis": "right"})
    body["shots"][2].update(dialogue="Тест", duration=2, director={"hold_after_line": True})
    for profile in ("ark25", "gateway_unknown"):
        body["profile"] = profile
        rows = api.post(ROOT + "/preview", headers=UI, json=body).json()["document"]["shots"]
        assert all("DIRECTOR_PROFILE_UNVERIFIED" in row["warnings"] for row in rows)
        assert all("director" not in row for row in rows)
    body["profile"] = "image_brief"
    first, second, third = api.post(ROOT + "/preview", headers=UI, json=body).json()["document"]["shots"]
    assert set(first["director"]["cues"]) == {"camera", "world"}
    assert "справа от оси" in second["prompt"] and "шкаф" not in second["prompt"]
    assert "DIRECTOR_SCENE_LINK_UNAVAILABLE" in second["warnings"]
    assert "director" not in third
    body["profile"] = "text_brief"
    first, _, third = api.post(ROOT + "/preview", headers=UI, json=body).json()["document"]["shots"]
    assert "DIRECTOR_CAMERA_CUE_CONFLICT" in first["warnings"]
    assert "взмах" not in first["prompt"] and "книга" not in first["prompt"]
    assert "моргание" in first["prompt"]
    assert "DIRECTOR_EDIT_HOLD_TOO_SHORT" in third["warnings"]


def test_director_respects_explicit_lighting_and_requires_named_source(studio):
    api, _ = studio
    key, _ = character(api)
    body = plan(key)
    body.update(profile="text_brief", director={})
    body["shots"][0]["director"] = {"light_side": "right"}
    body["shots"][1].update(lighting_direction="Ceiling spill", director={
        "continues_scene": True, "light_source": "desk lamp", "light_side": "left",
    })
    body["shots"][2]["director"] = {"continues_scene": True}
    first, second, third = api.post(ROOT + "/preview", headers=UI, json=body).json()["document"]["shots"]
    assert "DIRECTOR_LIGHT_SOURCE_REQUIRED" in first["warnings"]
    assert "DIRECTOR_LIGHT_OVERRIDE" in second["warnings"] and "Ceiling spill" in second["prompt"]
    assert all("director" not in row and "desk lamp" not in row["prompt"] for row in (first, second, third))
