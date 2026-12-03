import hashlib
import json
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
