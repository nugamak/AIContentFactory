import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from factory.backend.creative import vace_pilot as pilot, vace_worker as worker
from test_creative_library import ROOT, UI, studio
from test_creative_reference_cut import story
from test_pipeline_prepare import media_settings, tools_or_skip


@pytest.mark.parametrize("value", ["//example.invalid/share", r"\\example.invalid\share", "https://example.invalid"])
def test_explicit_network_paths_refused_before_lookup(value):
    with pytest.raises(ValueError, match="VACE_LOCAL_PATH_REQUIRED"):
        worker.local_path(value)


def test_daily_topic_and_eligible_identity_view_are_used(story, monkeypatch):
    _, engine, packet, choices, _, _ = story
    shot = packet["shots"][0]
    original = pilot.generation_prompt(packet, shot)
    changed = pilot.generation_prompt({**packet, "scenario":"Another topic"}, shot)
    assert original.startswith(packet["scenario"] + "\n") and original.endswith(shot["prompt"])
    assert changed != original
    monkeypatch.setattr(pilot.reference_cut, "selection_options", lambda *_: [
        {"number":1, "options":[{"digest":choices[0], "role":"environment", "media":"image"}]}])
    with engine.connect() as conn, pytest.raises(ValueError, match="VACE_PINNED_FICTIONAL_IMAGE_REQUIRED"):
        pilot.reference(conn, "gaming", packet, 1, choices[0])


def test_exact_model_store_rejects_absence_unlisted_and_altered_bytes(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="VACE_PINNED_STORE_MISSING"):
        worker.verify_store(tmp_path / "absent")
    with pytest.raises(ValueError, match="VACE_PINNED_FILES_INCOMPLETE"):
        worker.verify_store(tmp_path)
    original = json.loads(worker.MANIFEST.read_bytes())
    assert len(original["files"]) == 17 and sum(r["size_bytes"] for r in original["files"]) == 19_037_105_642
    store = tmp_path / "small-store"
    store.mkdir()
    data = b"local only"
    pinned = [{"path":"demo.safetensors","size_bytes":10,"sha256_lfs":hashlib.sha256(data).hexdigest()},
              {"path":"config.json","size_bytes":10,"sha256_lfs":None,
               "git_blob_sha1":hashlib.sha1(b"blob 10\0" + data, usedforsecurity=False).hexdigest()}]
    substitute = tmp_path / "fixture.json"
    substitute.write_text(json.dumps({**original,"files":pinned}), encoding="utf8")
    monkeypatch.setattr(worker, "MANIFEST", substitute)
    for row in pinned:
        (store / row["path"]).write_bytes(data)
    worker.verify_store(store)
    (store/"config.json").write_bytes(b"local test")
    with pytest.raises(ValueError, match="VACE_HASH_MISMATCH"):
        worker.verify_store(store)
    (store/"extra.py").write_bytes(b"")
    with pytest.raises(ValueError, match="VACE_PINNED_FILES_INCOMPLETE"):
        worker.verify_store(store)


def test_gguf_layout_preserves_pinned_artifact_identities(tmp_path):
    approved = json.loads((Path(__file__).parents[1] / "docs/oss/VACE_GGUF_PREFLIGHT.json").read_bytes())
    files = json.loads(worker.GGUF_MANIFEST.read_bytes())["files"]
    assert files == [{k: v for k, v in row.items() if k != "url"} for row in approved["candidate_files"]]
    assert len(files) == 12 and sum(row["size_bytes"] for row in files) == 5_247_336_644
    with pytest.raises(ValueError, match="VACE_PINNED_FILES_INCOMPLETE"):
        worker.verify_gguf_store(tmp_path)
    with pytest.raises(ValueError, match="VACE_UNKNOWN_LAYOUT_OR_GUIDE"):
        pilot.run_pilot(None, None, "gaming", {}, 1, "", "", 1, "", "", tmp_path, push_in=True)


def test_no_model_no_inference_no_output_and_rights_first(story, migrated, tmp_path):
    _, engine, packet, choices, _, _ = story
    out = tmp_path / "shot"
    def run(new_packet, digest, grant, slug="gaming"):
        return pilot.run_pilot(migrated, engine, slug, new_packet, 1, digest, grant, 7,
                               sys.executable, tmp_path/"absent", out)
    for p, d, grant, slug, reason in [
        (packet,choices[0],"","gaming","VACE_CONDITIONING_EVIDENCE_REQUIRED"),
        (packet,choices[0],"Permission","food","VACE_INVALID_INPUT"),
        ({**packet,"scenario":"changed"},choices[0],"Permission","gaming","VACE_SINGLE_CAST_FROZEN_PACKET_REQUIRED"),
        (packet,choices[1],"Permission","gaming","VACE_PINNED_FICTIONAL_IMAGE_REQUIRED"),
        (packet,choices[0],"Permission","gaming","VACE_PINNED_STORE_MISSING"),
    ]:
        with pytest.raises(ValueError, match=reason):
            run(p, d, grant, slug)
        assert not out.exists()


def test_gguf_receipt_binds_verified_sources_before_exposing_output(story, migrated, tmp_path, monkeypatch):
    _, engine, packet, choices, _, _ = story
    expected = hashlib.sha256(worker.GGUF_MANIFEST.read_bytes()).hexdigest()
    runtime = {"model_layout": "vace-1.3b-gguf-q4k", "manifest_sha256": "0" * 64}

    def fake_worker(args, cwd, **kwargs):
        assert args[-1] == "gguf"
        assert json.loads((cwd / "shot.json").read_bytes())["push_in"] is True
        (cwd / "runtime.json").write_text(json.dumps(runtime), encoding="utf8")
        return SimpleNamespace(returncode=0)

    def fake_encode(settings, work, stage, size):
        video = stage / "pilot.mp4"
        video.write_bytes(b"fixture")
        return video

    monkeypatch.setattr(pilot, "subprocess", SimpleNamespace(run=fake_worker))
    monkeypatch.setattr(pilot, "_encode", fake_encode)
    output = tmp_path / "export"
    args = (migrated, engine, "gaming", packet, 1, choices[0], "Owned drawing", 7, sys.executable, tmp_path, output)
    with pytest.raises(ValueError, match="VACE_GGUF_MANIFEST_RECEIPT_MISMATCH"):
        pilot.run_pilot(*args, model_layout="gguf", push_in=True)
    assert not output.exists()
    runtime["manifest_sha256"] = expected
    receipt = pilot.run_pilot(*args, model_layout="gguf", push_in=True)
    files = json.loads(worker.GGUF_MANIFEST.read_bytes())["files"]
    assert receipt["model_layout"] == runtime["model_layout"]
    assert {(r["repo"], r["revision"]) for r in receipt["model_sources"]} == {(f["repo"], f["revision"]) for f in files}
    assert json.loads((output / "shot/receipt.json").read_bytes()) == receipt


def test_pilot_preserves_account_rights_during_inference_fixture(story, migrated, tmp_path, monkeypatch):
    api, engine, packet, choices, actor, payload = story
    settings = media_settings(migrated)
    tools_or_skip(settings)
    def simulated_worker(args, cwd, **kwargs):
        assert args[1:3] == ["-I","-B"] and kwargs["timeout"] == 1800
        exact = json.loads((cwd/"shot.json").read_bytes())
        assert exact["prompt"] == packet["scenario"]+"\n"+packet["shots"][0]["prompt"]
        # Only simulate the uninstalled inference checkpoint. Run the real FFmpeg postcondition.
        from test_creative_reference_cut import png
        img = png((30,70,80))
        for i in range(worker.FRAMES):
            (cwd/f"frame-{i:02}.png").write_bytes(img)
        (cwd/"runtime.json").write_text("{}", encoding="utf8")
        return SimpleNamespace(returncode=0)
    # FFmpeg uses subprocess.Popen separately. Patching the pilot namespace preserves FFmpeg.run.
    monkeypatch.setattr(pilot, "subprocess", SimpleNamespace(run=simulated_worker))
    original = pilot._encode
    def after_encoder(settings, work, out, size):
        # The 32x32 test worker frames cannot pass an output contract for 256x256.
        with pytest.raises(ValueError, match="VACE_MEDIA_POSTCONDITION_FAILED"):
            original(settings, work, out, size)
        p = out/"pilot.mp4"
        assert p.stat().st_size > 0
        changed = api.put(f"{ROOT}/characters/{actor}?expected=1", headers=UI, json={**payload,"references":[]})
        assert changed.status_code == 200
        return p
    monkeypatch.setattr(pilot, "_encode", after_encoder)
    with pytest.raises(ValueError, match="VACE_PINNED_FICTIONAL_IMAGE_REQUIRED"):
        pilot.run_pilot(settings, engine, "gaming", packet, 1, choices[0], "Explicit conditioning for test art",
                        7, sys.executable, tmp_path/"model", tmp_path/"published")
    assert not (tmp_path/"published").exists()
