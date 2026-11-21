"""S2.3-A: the actual packaged font, filter, immutable versions and approval subject."""
import hashlib

import pytest
from master_helpers import UI, artifact_row, file_of, item_row, render_ctx, rendered, request, run, status
from master_helpers import media, s2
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
    from fastapi.testclient import TestClient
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
