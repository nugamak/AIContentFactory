import os
from hashlib import sha256
from pathlib import Path

import pytest

from factory.backend.avatar import service, speech
from factory.backend.avatar import speech_paths
from factory.backend.avatar.audio import pcm
from factory.backend.core.atomic import sha256_file
from test_avatar_studio import AVATAR, ROOT, UI, body, ready, start, studio, wav  # noqa: F401


@pytest.mark.skipif(os.name != "nt", reason="Windows drive and reparse semantics")
def test_speech_dashboard_never_probes_network_paths(settings, tmp_path, monkeypatch):
    from types import SimpleNamespace
    import stat

    binary = tmp_path / "piper.exe"
    binary.write_bytes(b"test runtime")
    base = settings.model_copy(update={"avatar_espeak_bin":None, "avatar_piper_bin":binary,
                                       "avatar_piper_sha256":sha256_file(binary)})
    # All drive classifications and reparse attributes below are synthetic. No network target is contacted.
    junction = tmp_path / "linked-directory"
    original = Path.lstat
    def safe_stat(path):
        assert path.drive == tmp_path.drive and junction not in path.parents
        if path == junction:
            return SimpleNamespace(st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT, st_mode=stat.S_IFDIR)
        return original(path)
    monkeypatch.setattr(Path, "lstat", safe_stat)
    monkeypatch.setattr(speech_paths, "_drive_type", lambda root: 3 if root == tmp_path.anchor else 4)
    mapped = Path("Z:/voices" if tmp_path.drive.upper() != "Z:" else "Y:/voices")
    for folder in (Path(r"\\fixture.invalid\voices"), mapped, junction):
        configured = base.model_copy(update={"avatar_piper_models":folder})
        assert speech.configured_profiles(configured) == []
        with pytest.raises(service.AvatarError, match="AVATAR_TTS_UNCONFIGURED"):
            speech.piper_speech.paths(configured, "piper-denis-ru/1")
        for field in ("avatar_espeak_bin", "avatar_piper_bin"):
            redirected = configured.model_copy(update={field:folder / "speech.exe", "avatar_espeak_sha256":"a"*64})
            assert speech.configured_profiles(redirected) == []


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


@pytest.mark.parametrize("profile", ["espeak-ru/1", "piper-denis-ru/1", "piper-joe-en-us/1"])
def test_speech_uses_saved_profile_and_feeds_existing_avatar_job(ready, monkeypatch, profile):
    api, _, _ = ready
    original = body(api)
    key = original["character_id"]
    bible = {"name": "Test", "person": "fictional", "traits": {}, "avatar_voice": profile}
    url = f"{ROOT}/characters/{key}?expected=1"
    assert api.put(url, headers=UI, json={**bible, "person": "real"}).status_code == 422
    assert api.put(url, headers=UI, json=bible).status_code == 200
    assert api.get(AVATAR + "/characters").json()[0]["voices"] == {"2": profile}
    request = {"character_id": key, "character_version": 2, "text": "Привет", "seconds": 5}

    def generate(_settings, voice, text, seconds):
        assert (voice, text, seconds) == (profile, "Привет", 5)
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


def test_denis_pronunciation_is_scoped_to_plain_words_and_respects_user_stress():
    project = speech.piper_speech.clear_input
    assert project("Лиса шуршит листьями.") == "Лиса́ шур-шит листьями."
    assert project("Она замерла, вглядываясь.") == "Она за́меррла, [[vgɡː]]ля́дываясь."
    assert project("Шорох. ..") == "Шорох."
    assert project("Шар плавно летит.") == "Шар. плавно летит."
    assert project("Ветер стих.") == "Ветер стих."
    raw = "ЛИСА, Алиса, Ли́са, Лиса-то, лиса42, у_лиса, Alice, стёрла."
    assert project(raw) == raw


def test_denis_articulation_is_contextual_and_never_uses_caller_phonemes():
    piper = speech.piper_speech
    project = piper.articulate_input
    assert project("Шар плавно завихряется.") == "[[ʃˈɑɹr]] плавно [[zʌvʲˌixː]]ря́ется."
    assert project("Шар летит. Шар!") == "Шар летит. Шар!"
    assert project("Идёт, вглядываясь.") == "Идёт, [[vgɡːɭʲˈɑdyvʌjʌsʲ]]."
    assert project("Вглядываясь, она замерла.") == piper.clear_input("Вглядываясь, она замерла.")
    assert project("Звонит. Договор, квартал.") == "Звони́т. Догово́р, кварта́л."
    text = "Зво́нит. ШАР плывёт. Ли́са Шар-1 лиса_2. На шаре. Alice."
    assert project(text) == text
    assert project("Лиса шуршит.") == "Лиса́ шур-шит."
    for unsafe in ("[[ipa]]", "Шар [[", "]] звонит"):
        with pytest.raises(service.AvatarError, match="AVATAR_TTS_TEXT_INVALID"):
            project(unsafe)


def test_only_complete_overruns_qualify_for_a_pacing_retry(settings, monkeypatch):
    from test_creative_reference_cut import owned_wave
    piper = speech.piper_speech
    recording = owned_wave(5.01)

    def fake_render(settings, profile, text, output, *, recipe):
        output.write_bytes(recording)

    monkeypatch.setattr(piper, "render", fake_render)
    with pytest.raises(speech.LineOverrun, match="AVATAR_TTS_WAV_INVALID"):
        speech.synthesize(settings, "piper-denis-ru/1", "Проверка.", 5, recipe=piper.ARTICULATE_LINE)
    recording = recording[:-10]
    with pytest.raises(service.AvatarError, match="AVATAR_TTS_WAV_INVALID") as invalid:
        speech.synthesize(settings, "piper-denis-ru/1", "Проверка.", 5, recipe=piper.ARTICULATE_LINE)
    assert not isinstance(invalid.value, speech.LineOverrun)


def test_piper_checks_each_voice_and_refuses_a_modified_config(settings, tmp_path, monkeypatch):
    piper = speech.piper_speech
    profile = "piper-denis-ru/1"
    binary, model, config = (tmp_path / name for name in ("piper.exe", "denis.onnx", "denis.onnx.json"))
    for path in (binary, model, config):
        path.write_bytes(path.name.encode())
    settings = settings.model_copy(update={"avatar_piper_bin": binary, "avatar_piper_sha256": sha256_file(binary),
                                            "avatar_piper_models": tmp_path})
    monkeypatch.setitem(piper.VOICES, profile, ("denis", sha256_file(model), sha256_file(config)))
    assert speech.configured_profiles(settings) == [profile]
    def generate(exe, args, *, cwd, timeout):
        assert exe == binary and args == ["--model", str(model), "--input-file", "line.txt", "--output-file", "speech.wav"]
        assert (cwd / "line.txt").read_text(encoding="utf-8") == "Привет"
        (cwd / "speech.wav").write_bytes(wav())
        return piper.ffmpeg.RunResult(0, "", "")
    monkeypatch.setattr(piper.ffmpeg, "run", generate)
    assert speech.synthesize(settings, profile, "Привет", 5) == wav()

    def stable(exe, args, *, cwd, timeout):
        assert args[6:] == ["--noise-scale", "0", "--noise-w-scale", "0", "--volume", "0.60"]
        return generate(exe, args[:6], cwd=cwd, timeout=timeout)

    monkeypatch.setattr(piper.ffmpeg, "run", stable)
    assert speech.synthesize(settings, profile, "Привет", 5, recipe=piper.STABLE_LINE) == wav()
    with pytest.raises(service.AvatarError, match="AVATAR_TTS_UNCONFIGURED"):
        speech.synthesize(settings, profile, "Привет", 5, recipe="unknown")
    def clear(exe, args, *, cwd, timeout):
        assert args[6:] == ["--noise-scale", "0", "--noise-w-scale", "0", "--volume", "0.60",
                            "--length-scale", "1.06"]
        assert (cwd / "line.txt").read_text(encoding="utf-8") == "Тропа́ замёрзла."
        (cwd / "speech.wav").write_bytes(wav())
        return piper.ffmpeg.RunResult(0, "", "")

    monkeypatch.setattr(piper.ffmpeg, "run", clear)
    assert speech.synthesize(settings, profile, "Тропа замёрзла.", 5, recipe=piper.CLEAR_LINE) == wav()
    with pytest.raises(service.AvatarError, match="AVATAR_TTS_TEXT_INVALID"):
        speech.synthesize(settings, profile, "[[test]]", 5, recipe=piper.CLEAR_LINE)
    def articulate(exe, args, *, cwd, timeout):
        assert args[6:] == ["--noise-scale", "0", "--noise-w-scale", "0", "--volume", "0.60",
                            "--length-scale", "1.06"]
        assert (cwd / "line.txt").read_text(encoding="utf-8") == "[[ʃˈɑɹr]] плывёт."
        (cwd / "speech.wav").write_bytes(wav())
        return piper.ffmpeg.RunResult(0, "", "")

    monkeypatch.setattr(piper.ffmpeg, "run", articulate)
    assert speech.synthesize(settings, profile, "Шар плывёт.", 5, recipe=piper.ARTICULATE_LINE) == wav()
    config.write_bytes(b"changed")
    with pytest.raises(service.AvatarError, match="AVATAR_TTS_RUNTIME_CHANGED"):
        speech.synthesize(settings, profile, "Привет", 5)
    config.unlink()
    assert profile not in speech.configured_profiles(settings)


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
