import os
from hashlib import sha256
from pathlib import Path

import pytest

from factory.backend.avatar import service, speech
from factory.backend.avatar.audio import pcm
from factory.backend.core.atomic import sha256_file
from test_avatar_studio import AVATAR, ROOT, UI, body, ready, start, studio, wav  # noqa: F401


@pytest.mark.parametrize(("profile", "text"), [
    ("espeak-ru/1", "Привет из студии."),
    ("espeak-en-us/1", "Hello from the studio."),
])
def test_real_espeak_generates_repeatable_speech(settings, profile, text):
    configured = os.environ.get("FACTORY_TEST_ESPEAK_BIN")
    if configured is None:
        pytest.skip("Set FACTORY_TEST_ESPEAK_BIN to run the external speech acceptance")
    binary = Path(configured)
    assert binary.is_absolute() and binary.is_file(), configured
    settings = settings.model_copy(update={"avatar_espeak_bin": binary, "avatar_espeak_sha256": sha256_file(binary)})
    first = speech.synthesize(settings, profile, text, 5)
    samples, rate, channels = pcm(first, 5)
    assert rate == 22_050 and channels == 1 and any(samples)
    assert speech.synthesize(settings, profile, text, 5) == first


def test_speech_uses_saved_profile_and_feeds_existing_avatar_job(ready, monkeypatch):
    api, _, _ = ready
    original = body(api)
    key = original["character_id"]
    bible = {"name": "Test", "person": "fictional", "traits": {}, "avatar_voice": "espeak-ru/1"}
    url = f"{ROOT}/characters/{key}?expected=1"
    assert api.put(url, headers=UI, json={**bible, "person": "real"}).status_code == 422
    assert api.put(url, headers=UI, json=bible).status_code == 200
    assert api.get(AVATAR + "/characters").json()[0]["voices"] == {"2": "espeak-ru/1"}
    request = {"character_id": key, "character_version": 2, "text": "Привет", "seconds": 5}

    def generate(_settings, voice, text, seconds):
        assert (voice, text, seconds) == ("espeak-ru/1", "Привет", 5)
        return wav()

    monkeypatch.setattr(speech, "synthesize", generate)
    forbidden = api.post(AVATAR.replace("gaming", "food") + "/speech", headers=UI, json=request)
    assert forbidden.status_code == 404
    older = api.post(AVATAR + "/speech", headers=UI, json={**request, "character_version": 1})
    assert older.json()["detail"]["code"] == "AVATAR_TTS_PROFILE_REQUIRED"
    response = api.post(AVATAR + "/speech", headers=UI, json=request)
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert response.headers["cache-control"] == "private, no-store"
    assert response.content == wav()
    saved = api.post(ROOT + "/references?media=audio&rights=OWN", headers=UI, content=response.content)
    assert saved.json()["digest"] == sha256(response.content).hexdigest()
    payload = {**original, "character_version": 2, "seconds": 5, "audio_sha256": saved.json()["digest"]}
    assert start(api, payload)["replayed"] is False
    assert start(api, payload)["replayed"] is True


def test_external_runtime_receives_utf8_and_rejects_bad_wav_or_changed_pin(settings, tmp_path, monkeypatch):
    binary = tmp_path / "espeak-ng.exe"
    binary.write_bytes(b"fixture")
    settings = settings.model_copy(update={"avatar_espeak_bin": binary, "avatar_espeak_sha256": sha256_file(binary)})
    data = wav()

    def render(argv, **kwargs):
        assert argv[0] == str(binary)
        assert argv[1:6] == ["--stdin", "-b", "1", "-v", "ru"]
        assert kwargs["input"] == "Привет".encode()
        assert kwargs["timeout"] == 15
        Path(kwargs["cwd"], argv[-1]).write_bytes(data)

    monkeypatch.setattr(speech.subprocess, "run", render)
    assert speech.synthesize(settings, "espeak-ru/1", "Привет", 5) == data
    data = wav(80001)
    with pytest.raises(service.AvatarError, match="AVATAR_TTS_WAV_INVALID"):
        speech.synthesize(settings, "espeak-ru/1", "Привет", 5)
    binary.write_bytes(b"changed")
    with pytest.raises(service.AvatarError, match="AVATAR_TTS_RUNTIME_CHANGED"):
        speech.synthesize(settings, "espeak-ru/1", "Привет", 5)
