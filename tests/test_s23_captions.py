"""S2.3-A: the actual packaged font, filter, immutable versions and approval subject."""
import hashlib
from types import SimpleNamespace

import pytest
from master_helpers import UI, artifact_row, file_of, item_row, render_ctx, rendered, request, run, status
from master_helpers import media, s2, short_version, version_row
from selection_helpers import build_doc, make_view
from sqlalchemy import update
from test_pipeline_prepare import env as prepare_env
from test_s2_approval import approve, decisions_of, refused

from factory.backend.core import ffmpeg as ff
from factory.backend.core.ids import hash_payload
from factory.backend.database.base import write_transaction
from factory.backend.database.models import ContentItem
from factory.backend.jobs.queue import JobQueue
from factory.backend.review import captions, master, service
from factory.backend.settings import Settings


def test_resolve_only_bound_supported_preferences():
    data = {"font": "Inter", "subtitles": {"enabled": True, "style": "default", "karaoke": True, "max_words_per_line": 3}}
    ref = hash_payload(data)
    snapshot = {"caption_preset_ref": ref, "caption_preferences": {"schema": 1, "sha256": ref, "payload": data}}
    frozen = captions.resolve(ref, snapshot)
    assert captions.valid(frozen) and frozen["style"]["max_words_per_line"] == 3
    data["font"] = "Arial"
    with pytest.raises(ValueError):
        captions.resolve(ref, snapshot)
    assert frozen["style"]["family"] == "Inter" and frozen["style"]["font_sha256"] == captions.FONT_SHA256
    assert not captions.valid({**frozen, "enabled": 1})
    assert not captions.valid({"enabled": True, "style": {**frozen["style"], "size": 68.0}})
    assert not captions.valid({"enabled": True, "style": {**frozen["style"], "font_sha256": "0"*64}})


def test_changed_font_fails_before_render(tmp_path, monkeypatch):
    font = tmp_path / "modified.ttf"
    font.write_bytes(b"other font")
    monkeypatch.setattr(captions, "FONT_FILE", font)
    with pytest.raises(ValueError, match="SHA-256"):
        captions.stage_files(tmp_path, captions.enabled(4)["style"], None, {})
    assert not (tmp_path / "fonts").exists()


def test_libass_cwd_only_accepts_a_shorter_name_for_the_same_directory(tmp_path, monkeypatch):
    # Spell an existing directory through long components without creating links or requiring Windows privileges.
    padding = tmp_path
    for _ in range(4):
        padding = padding / ("caption-directory-" * 4)
    padding.mkdir(parents=True)
    directory = padding.joinpath("..", "..", "..", "..")
    other = tmp_path / "other"
    other.mkdir()
    assert directory.samefile(tmp_path)
    monkeypatch.setattr(captions, "os", SimpleNamespace(name="nt"))
    for candidate in (other, None, directory, tmp_path / "missing"):
        monkeypatch.setattr(captions, "_windows_short_name", lambda _, value=candidate: value)
        assert captions.libass_workdir(directory) == directory
    monkeypatch.setattr(captions, "_windows_short_name", lambda _: tmp_path)
    assert captions.libass_workdir(directory) == tmp_path


def test_libass_skips_native_lookup_for_short_paths_and_non_windows(tmp_path, monkeypatch):
    from pathlib import Path

    def unexpected(_):
        pytest.fail("a short or non-Windows path does not need a Windows alias")

    monkeypatch.setattr(captions, "_windows_short_name", unexpected)
    monkeypatch.setattr(captions, "os", SimpleNamespace(name="nt"))
    assert captions.libass_workdir(Path("short")) == Path("short")
    monkeypatch.setattr(captions, "os", SimpleNamespace(name="posix"))
    long_path = tmp_path / ("directory" * 32)
    assert captions.libass_workdir(long_path) == long_path


@pytest.mark.parametrize("phrase", ["Съешь ещё этих булок", "The quick brown fox", r"{\fnArial} \N JSON"])
def test_real_libass_selects_inter_and_paints_only_inside_the_clip_cue(tmp_path, phrase):
    from test_pipeline_prepare import tools_or_skip
    tools = tools_or_skip(Settings())
    view = make_view(build_doc([(1.0, "before"), (0.6, phrase), (0.7, "after")]))
    rng = {"first_word": 1, "last_word": len(view.words)-2, "start_us": view.words[1].start_us-400_000,
           "end_us": view.words[-2].end_us+400_000}
    captions.stage_files(tmp_path, captions.enabled(4)["style"], view, rng)
    ass = (tmp_path/"captions.ass").read_text(encoding="utf-8-sig")
    assert "before" not in ass and "after" not in ass and "Dialogue: 0,0:00:00.40," in ass
    assert hashlib.sha256((tmp_path/"fonts"/"Inter-Regular.ttf").read_bytes()).hexdigest() == captions.FONT_SHA256
    args = ["-nostdin", "-hide_banner", "-f", "lavfi", "-i", "color=black:s=540x960:r=5:d=1",
            "-vf", "ass=filename=captions.ass:fontsdir=fonts", "-f", "framemd5", "-"]
    result = ff.run(tools.ffmpeg, args, cwd=tmp_path, timeout=30)
    assert result.ok and captions.selected_face(result.stderr), result.stderr
    hashes = [line.rsplit(",", 1)[1].strip() for line in result.stdout.splitlines() if not line.startswith("#")]
    assert len(hashes) == 5 and hashes[0] == hashes[1] and hashes[0] != hashes[3]
    assert not captions.selected_face(result.stderr + "\n[Parsed_ass_0 @ 0abc] fontselect: (Inter, 400, 0) -> ArialMT, 0, ArialMT")
    assert not captions.selected_face(result.stderr.replace("Inter-Regular.ttf", "system.ttf"))


def test_new_version_requires_its_own_burned_master_and_decision(s2):
    row = s2.items[0]
    original, plain = rendered(s2, row, framing="CENTER")
    approve(s2, row, original["id"], plain["id"])
    before = decisions_of(s2, row["id"])
    v = service.edit_view(s2.engine, s2.paths, s2.account, row["id"])
    args = dict(client_request_id="caption-test", expected_item_version=v["item_version"],
                based_on_version_id=original["id"], first_word=v["range"]["first_word"],
                last_word=v["range"]["last_word"], framing_policy=v["framing"], captions_enabled=True)
    def save(**over):
        return service.create_version(s2.engine, s2.paths, s2.account, row["id"], **{**args, **over})

    made = save()["version"]
    assert save()["replayed"]
    refused("IDEMPOTENCY_KEY_REUSED", save, captions_enabled=False)
    assert made["id"] != original["id"] and made["range"] == v["range"]
    assert made["captions"] == captions.enabled(4)
    assert item_row(s2, row["id"])["review_state"] == "NEW"
    assert decisions_of(s2, row["id"]) == before
    assert status(s2, row)["state"] == "NOT_STARTED"
    refused("RENDER_MISMATCH", approve, s2, row, made["id"], plain["id"])

    assert request(s2, row, made["id"])["approval_render"]["state"] == "QUEUED"
    ctx = render_ctx(s2)
    result = run(ctx)
    JobQueue(s2.engine).complete(ctx.lease, result)
    burned = artifact_row(s2, result["artifact_id"])
    assert burned["id"] != plain["id"] and burned["sha256"] != plain["sha256"]
    assert burned["producer"]["params"]["font_sha256"] == captions.FONT_SHA256
    assert burned["producer"]["algo"] == captions.RENDER_ALGO and plain["producer"]["algo"] == master.RENDER_ALGO
    assert request(s2, row, made["id"])["approval_render"]["artifact_id"] == burned["id"]
    # Mutating the caption input after render must not create an approval or alter the master.
    transcript = file_of(s2, artifact_row(s2, original["payload"]["transcript"]["artifact_id"]))
    saved = transcript.read_bytes()
    transcript.write_bytes(b"!" + saved[1:])
    refused("TRANSCRIPT_CHANGED", approve, s2, row, made["id"], burned["id"])
    assert decisions_of(s2, row["id"]) == before
    transcript.write_bytes(saved)
    approve(s2, row, made["id"], burned["id"])
    history = decisions_of(s2, row["id"])
    assert history[:-1] == before
    assert (history[-1]["edit_version_id"], history[-1]["subject_artifact_id"], history[-1]["subject_artifact_sha256"]
            ) == (made["id"], burned["id"], burned["sha256"])
    assert hashlib.sha256(file_of(s2, plain).read_bytes()).hexdigest() == plain["sha256"]

    # Clients that omit the optional flag keep the frozen captions on subsequent edits.
    current = item_row(s2, row["id"])
    args.update(expected_item_version=current["version"], based_on_version_id=made["id"], client_request_id="next-edit")
    del args["captions_enabled"]
    next_version = save()["version"]
    assert next_version["captions"] == made["captions"]
    assert item_row(s2, row["id"])["review_state"] == "NEW"
    refused("VERSION_SUPERSEDED", approve, s2, row, made["id"], burned["id"])


def test_api_enable_from_virtual_seed_preserves_exact_interval_and_is_replayable(s2, tmp_path):
    from tests.loopback_client import TestClient
    from factory.backend.api.app import create_app

    path = "/api/accounts/gaming/content-items/" + s2.items[0]["id"] + "/edit"
    with TestClient(create_app(s2.settings, ui_dir=tmp_path / "no-ui")) as client:
        view = client.get(path).json()
        body = {"expected_item_version": view["item_version"], "based_on_version_id": None,
                "first_word": view["range"]["first_word"], "last_word": view["range"]["last_word"],
                "framing_policy": view["framing"], "captions_enabled": True}
        headers = {**UI, "Idempotency-Key": "enable-captions"}
        assert client.post(path + "/versions", headers=headers, json={**body, "captions_enabled": "yes"}).status_code == 422
        saved = client.post(path + "/versions", headers=headers, json=body)
        assert saved.status_code == 200, saved.text
        assert client.post(path + "/versions", headers=headers, json=body).json()["replayed"]
        seed, captioned = client.get(path + "/versions").json()["versions"]
        assert seed["captions"] == {"enabled": False} and captioned["captions"] == captions.enabled(4)
        assert seed["range"] == captioned["range"] == view["range"]
        assert captioned["based_on_version_id"] == seed["id"]


def test_unknown_preset_refuses_only_enable_without_writing_a_seed(s2):
    row = s2.items[0]
    with write_transaction(s2.engine) as conn:
        conn.execute(update(ContentItem).where(ContentItem.id == row["id"]).values(caption_preset_ref="unavailable@1"))
    view = service.edit_view(s2.engine, s2.paths, s2.account, row["id"])
    args = dict(expected_item_version=view["item_version"], based_on_version_id=None, client_request_id="unknown-style",
                first_word=view["range"]["first_word"], last_word=view["range"]["last_word"], framing_policy="CENTER")
    refused("CAPTION_PRESET_UNKNOWN", service.create_version, s2.engine, s2.paths, s2.account, row["id"],
            **args, captions_enabled=True)
    assert service.versions(s2.engine, s2.account, row["id"])["versions"] == []
    assert service.create_version(s2.engine, s2.paths, s2.account, row["id"], **args)["version"]["captions"] == {
        "enabled": False}


@pytest.mark.parametrize("replacement", ["ёжик", "factory", r"{\b1}\N"])
def test_word_override_burns_only_text_at_the_original_time(tmp_path, replacement):
    from test_pipeline_prepare import tools_or_skip
    tools = tools_or_skip(Settings())
    view = make_view(build_doc([(0.4, "before"), (0.4, "original"), (0.4, "after")]))
    rng = {"first_word": 1, "last_word": 1, "start_us": view.words[1].start_us-200_000,
           "end_us": view.words[1].end_us+200_000}
    def sample(name, edits):
        work = tmp_path / name
        work.mkdir()
        captions.stage_files(work, captions.enabled(4)["style"], view, rng, edits)
        ass = (work/"captions.ass").read_text(encoding="utf-8-sig").splitlines()[-1].split(",", 9)
        args = ["-nostdin", "-hide_banner", "-f", "lavfi", "-i", "color=black:s=540x960:r=10:d=0.8",
                "-vf", "ass=filename=captions.ass:fontsdir=fonts", "-f", "framemd5", "-"]
        result = ff.run(tools.ffmpeg, args, cwd=work, timeout=30)
        assert result.ok and captions.selected_face(result.stderr), result.stderr
        return ass, [line.rsplit(",", 1)[1] for line in result.stdout.splitlines() if not line.startswith("#")]

    before, plain_frames = sample("original", None)
    after, corrected_frames = sample("corrected", {"1": replacement})
    assert before[:-1] == after[:-1] and before[-1] == view.words[1].text == "original"
    expected = "\\{\\\u2060b1\\}\\\u2060N" if replacement.startswith("{") else replacement
    assert after[-1] == expected
    assert len(plain_frames) == len(corrected_frames) == 8
    assert plain_frames[:2] == corrected_frames[:2] and plain_frames[6:] == corrected_frames[6:]
    assert plain_frames[2:6] != corrected_frames[2:6]


def test_word_edit_replay_restore_and_exact_master_approval(s2, tmp_path):
    from tests.loopback_client import TestClient
    from factory.backend.api.app import create_app

    item = s2.items[0]
    base = short_version(s2, item)
    path = "/api/accounts/gaming/content-items/" + item["id"] + "/edit"
    transcript = file_of(s2, artifact_row(s2, base["payload"]["transcript"]["artifact_id"]))
    digest = hashlib.sha256(transcript.read_bytes()).hexdigest()
    assert digest == base["payload"]["transcript"]["sha256"]

    def render_current(version):
        assert request(s2, item, version["id"])["approval_render"]["state"] == "QUEUED"
        ctx = render_ctx(s2)
        result = run(ctx)
        JobQueue(s2.engine).complete(ctx.lease, result)
        return artifact_row(s2, result["artifact_id"])

    with TestClient(create_app(s2.settings, ui_dir=tmp_path/"no-ui")) as client:
        view = client.get(path).json()
        words = view["words"]
        key = str(view["range"]["first_word"])
        def body(v):
            return dict(expected_item_version=v["item_version"], based_on_version_id=v["based_on_version_id"],
                        first_word=v["range"]["first_word"], last_word=v["range"]["last_word"], framing_policy=v["framing"])
        def post(key, data):
            return client.post(path+"/versions", headers={**UI, "Idempotency-Key": key}, json=data)

        enabled = post("enable-style", {**body(view), "captions_enabled": True}).json()["version"]
        old = render_current(enabled)
        def subtitles(version):
            return client.get(f"{path}/versions/{version['id']}/captions.srt")
        original_srt = subtitles(enabled)
        assert original_srt.status_code == 200 and original_srt.text.startswith("1\n")
        assert subtitles(base).json()["detail"]["code"] == "CAPTIONS_DISABLED"
        approve(s2, item, enabled["id"], old["id"])
        before = decisions_of(s2, item["id"])
        edit = body(client.get(path).json())
        for invalid in ({"01": "word"}, {key: ""}, {key: "two words"}, {key: "\n"}, {str(view["word_count"]): "word"}):
            assert post("invalid-word", {**edit, "caption_overrides": invalid}).status_code == 422
        corrected = {**edit, "caption_overrides": {key: "Фабрика"}}
        response = post("correct-word", corrected)
        assert response.status_code == 200, response.text
        new = response.json()["version"]
        assert post("correct-word", corrected).json()["replayed"]
        assert post("wrong-base", corrected).json()["detail"]["code"] == "STALE_VERSION"
        changed = post("correct-word", {**edit, "caption_overrides": {key: "Factory"}})
        assert changed.json()["detail"]["code"] == "IDEMPOTENCY_KEY_REUSED"
        assert new["captions"] == {**enabled["captions"], "overrides": {key: "Фабрика"}}
        assert new["range"] == enabled["range"] and new["payload_sha256"] != enabled["payload_sha256"]
        assert client.get(path).json()["words"] == words
        assert item_row(s2, item["id"])["review_state"] == "NEW" and decisions_of(s2, item["id"]) == before
        refused("RENDER_MISMATCH", approve, s2, item, new["id"], old["id"])
        current = render_current(new)
        assert current["id"] != old["id"] and current["sha256"] != old["sha256"]
        refused("RENDER_MISMATCH", approve, s2, item, new["id"], old["id"])
        approve(s2, item, new["id"], current["id"])
        decision = decisions_of(s2, item["id"])[-1]
        assert (decision["edit_version_id"], decision["subject_artifact_id"], decision["subject_artifact_sha256"]) == (
            new["id"], current["id"], current["sha256"])
        restored = post("restore-word", {**body(client.get(path).json()), "caption_overrides": {}}).json()["version"]
        assert restored["payload_sha256"] == enabled["payload_sha256"] and restored["id"] != enabled["id"]
        assert status(s2, item)["artifact_id"] == old["id"] and item_row(s2, item["id"])["review_state"] == "NEW"
        assert version_row(s2, new["id"])["payload"]["captions"] == new["captions"]
        assert client.get(path).json()["words"] == words
        assert hashlib.sha256(transcript.read_bytes()).hexdigest() == digest
        downloaded = subtitles(new)
        assert downloaded.status_code == 200 and "Фабрика" in downloaded.text
        assert downloaded.headers["content-type"] == "application/x-subrip; charset=utf-8"
        assert new["id"] in downloaded.headers["content-disposition"]
        assert subtitles(restored).content == subtitles(enabled).content == original_srt.content
        assert "Фабрика" not in original_srt.text
        for other_path in (path.replace("/gaming/", "/food/"), path.replace(item["id"], s2.items[1]["id"])):
            assert client.get(f"{other_path}/versions/{new['id']}/captions.srt").status_code == 404
        transcript.write_bytes(b"X" + transcript.read_bytes()[1:])
        assert subtitles(new).json()["detail"]["code"] == "TRANSCRIPT_CHANGED"


def test_font_selection_after_ffmpeg_progress_still_checks_every_face():
    prefix = "[Parsed_ass_0 @ 0000019286427b00] "
    loaded = prefix + r"Loading font file 'fonts\Inter-Regular.ttf'"
    inter = prefix + "fontselect: (Inter, 400, 0) -> Inter-Regular, 0, Inter-Regular"
    fallback = prefix + "fontselect: (Inter, 400, 0) -> ArialMT, 0, ArialMT"
    progress = "frame=100 fps=35 time=00:00:03.33\r"
    log = loaded + "\r\n" + progress + inter + "\r\n"
    assert captions.selected_face(log)
    assert not captions.selected_face(log + progress + fallback + "\r\n")
    assert not captions.selected_face(progress + inter)


def test_correction_follows_the_index_of_a_repeated_word_across_clip_boundaries():
    view = make_view(build_doc([(1.0, "again again again")]))
    rng = {"first_word": 0, "last_word": 2, "start_us": 0, "end_us": view.words[-1].end_us}
    style = captions.enabled(4)["style"]
    edits = {"1": "снова"}
    assert captions.document(style, view, rng, edits).splitlines()[-1].endswith(",again снова again")
    trimmed = {**rng, "first_word": 2, "start_us": view.words[2].start_us}
    assert captions.document(style, view, trimmed, edits) == captions.document(style, view, trimmed)
