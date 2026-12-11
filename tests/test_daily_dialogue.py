from uuid import uuid4

from factory.backend.services.daily_dialogue import speech
from test_creative_library import ROOT, UI, character, plan, studio  # noqa: F401
from test_creative_reference_cut import owned_wave
from test_social_daily import configure, prepare


def test_daily_voice_uses_saved_line_and_revision(studio, monkeypatch):
    api, _ = studio
    actor, bible = character(api, avatar_voice="piper-denis-ru/1")
    sheet = str(uuid4())
    storyboard = plan(actor)
    line = "Сегодня мы проверяем готовый выпуск."
    storyboard["shots"][1]["dialogue"] = line
    assert api.put(f"{ROOT}/plans/{sheet}?expected=0", headers=UI, json=storyboard).status_code == 200
    configure(api, "gaming", sheet)
    entry = prepare(api, "gaming")
    root = f"/api/accounts/gaming/social/daily/entries/{entry['id']}"
    assert api.put(f"{ROOT}/characters/{actor}?expected=1", headers=UI,
                   json={**bible, "avatar_voice":"piper-joe-en-us/1"}).status_code == 200
    monkeypatch.setattr(speech, "configured_profiles", lambda _: ["piper-denis-ru/1"])
    calls = []
    audio = owned_wave()

    def synthesize(_settings, voice, text, seconds):
        calls.append((voice, text, seconds))
        return audio

    monkeypatch.setattr(speech, "synthesize", synthesize)
    options = api.get(root + "/assembly-options").json()
    shots = options["shots"]
    assert not shots[0].get("speech") and not shots[2].get("speech")
    assert shots[1]["speech"] == {"text":line, "voice":"piper-denis-ru/1", "available":True, "seconds":5}
    endpoint = root + "/assembly/dialogue"
    body = {"scene_id": shots[1]["scene_id"], "packet_sha256": options["packet_sha256"]}
    assert api.post(endpoint.replace("/gaming/", "/food/"), headers=UI, json=body).status_code == 404
    assert api.post(endpoint, headers=UI, json={**body, "packet_sha256": "a" * 64}).status_code == 409
    assert api.post(endpoint, headers=UI, json={**body, "scene_id": shots[0]["scene_id"]}).status_code == 422
    assert api.post(endpoint, headers=UI, json={**body, "text": "replacement"}).status_code == 422
    assert calls == []
    result = api.post(endpoint, headers=UI, json=body)
    assert result.content == audio and result.headers["content-type"] == "audio/wav"
    assert calls == [("piper-denis-ru/1", line, 5)]
