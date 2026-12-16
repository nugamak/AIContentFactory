"""Registration and import. Only the last test uses the optional media runtime."""

import hashlib
import json
import struct
from pathlib import Path

import pytest

from factory.backend.core.ids import new_ulid
from factory.backend.database.models import Artifact
from factory.backend.pipeline import stem_origin as so
from factory.backend.pipeline.storage import MediaPaths
from tests.test_pipeline_ingest import (
    DATA, account_id, app_settings, client, engine, finalize, paths, rows, staged_upload,
)


def digest(value):
    return hashlib.sha256(value).hexdigest()


def delivery(store, account):
    # Simulate the protected, offline registry separately from the untrusted files.
    b = so.Bundle(store, account, digest(DATA))
    b.file("origin.json").parent.mkdir(parents=True)
    b.approval.parent.mkdir(parents=True)
    for role in so.ROLES:
        b.file(role + ".flac").write_bytes(role.encode())
    doc = {"profile": "linear-flac-48000-stereo-v1", "issuer": "studio", "export_id": "release-1",
           "source_sha256": b.sha, "samples": 48000, "tracks": {r: digest(r.encode()) for r in so.ROLES}}
    raw = json.dumps(doc).encode()
    b.file("origin.json").write_bytes(raw)
    pin = so.Approval(verifier="factory.stems/1", account_id=account, source_sha256=b.sha,
                      manifest_sha256=digest(raw), max_error_lsb24=1)
    b.approval.write_text(pin.model_dump_json(), encoding="utf-8")
    return b, doc


def test_receipt_is_account_scoped_immutable_and_not_a_rights_grant(client, app_settings, engine):
    store = paths(app_settings)
    owner = account_id(engine, "gaming")
    b, doc = delivery(store, owner)
    upload = staged_upload(client)
    assert finalize(client, upload, stem_origin="RECORDED").status_code == 422
    assert finalize(client, upload, rights={"class": "LICENSED"}).status_code == 422
    created = finalize(client, upload)
    assert created.status_code == 201 and created.json()["stem_origin"] == "RECORDED"
    assert "studio" not in created.text and "manifest_sha256" not in created.text
    original = rows(engine, Artifact, Artifact.id == upload)[0]
    saved = original["producer"]["stem_origin"]
    assert saved["delivery"] == doc and saved["approval"]["account_id"] == owner
    assert saved["approval"]["manifest_sha256"] == digest(b.file("origin.json").read_bytes())
    b.file("music.flac").unlink()
    replay = finalize(client, upload)
    assert replay.status_code == 200 and replay.json()["stem_origin"] == "RECORDED"
    again = finalize(client, staged_upload(client), {"confirm_current": True, "expected_rights_version": 1})
    assert again.json()["source_artifact_id"] == upload and again.json()["rights_snapshot"]["version"] == 2
    assert rows(engine, Artifact, Artifact.id == upload)[0]["producer"] == original["producer"]
    path = store.resolve_rel(owner, original["rel_path"])
    assert so.check_import(store, owner, b.sha, path) == {"status": "UNVERIFIED"}
    assert so.check_import(store, new_ulid(), b.sha, path) is None


def test_delivery_cannot_approve_itself_or_break_regular_import(client, app_settings, engine):
    b, _ = delivery(paths(app_settings), account_id(engine, "gaming"))
    b.approval.replace(b.file("origin.json").parent / "approval.json")
    upload = staged_upload(client)
    result = finalize(client, upload)
    assert result.status_code == 201 and result.json()["stem_origin"] == "UNVERIFIED"
    source = rows(engine, Artifact, Artifact.id == upload)[0]
    assert source["producer"]["stem_origin"] == {"status": "UNVERIFIED"}


@pytest.mark.parametrize("bad", [
    "copied-account", "wrong-source", "wrong-verifier", "wrong-residual", "wrong-pin", "bad-approval",
    "swap", "wrong-doc", "wrong-role", "wrong-source-bytes", "missing", "extra", "too-large",
    "clock", "boolean", "duplicate-key", "aliased-roles", "trailing", "truncated",
])
def test_mismatches_cannot_attest_stems(tmp_path, bad):
    store = MediaPaths(tmp_path / "media")
    owner = new_ulid()
    b, doc = delivery(store, owner)
    source = tmp_path / "source.mp4"
    source.write_bytes(DATA)
    manifest = b.file("origin.json")
    approval = json.loads(b.approval.read_bytes())
    if bad == "copied-account":
        approval["account_id"] = new_ulid()
    elif bad == "wrong-source":
        approval["source_sha256"] = "0" * 64
    elif bad == "wrong-verifier":
        approval["verifier"] = "unsupported"
    elif bad == "wrong-residual":
        approval["max_error_lsb24"] = 3
    elif bad == "wrong-pin":
        approval["manifest_sha256"] = "0" * 64
    elif bad == "swap":
        for tag, other in [("music", "dialogue"), ("dialogue", "music")]:
            b.file(tag + ".flac").write_bytes(other.encode())
            doc["tracks"][tag] = digest(other.encode())
        manifest.write_text(json.dumps(doc), encoding="utf-8")  # repacked local hashes, old independent pin
    elif bad == "wrong-role":
        b.file("music.flac").write_bytes(b"other")
    elif bad == "wrong-source-bytes":
        source.write_bytes(b"X" * len(DATA))
    elif bad == "missing":
        b.file("sfx.flac").unlink()
    elif bad == "too-large":
        manifest.write_bytes(b" " * 4097)
    elif bad == "truncated":
        manifest.write_bytes(b"{")
    elif bad == "trailing":
        manifest.write_bytes(manifest.read_bytes() + b" ")
    elif bad != "bad-approval":
        if bad == "extra":
            doc["path"] = "../music.flac"
        elif bad == "wrong-doc":
            doc["source_sha256"] = "f" * 64
        elif bad == "clock":
            doc["profile"] = "linear-flac-44100-stereo-v1"
        elif bad == "boolean":
            doc["samples"] = True
        elif bad == "aliased-roles":
            doc["tracks"]["music"] = doc["tracks"]["dialogue"]
        raw = json.dumps(doc).encode()
        if bad == "duplicate-key":
            raw = b'{"samples": 100,' + raw[1:]
        manifest.write_bytes(raw)
        approval["manifest_sha256"] = digest(raw)
    b.approval.write_bytes(b"{" if bad == "bad-approval" else json.dumps(approval).encode())
    assert so.check_import(store, owner, b.sha, source) == {"status": "UNVERIFIED"}


def test_registration_refuses_shares_before_file_access(tmp_path, monkeypatch):
    from factory.backend.pipeline.register_stems import register

    account = new_ulid()
    network = Path("//example.invalid/not-a-local-delivery/file")
    source = tmp_path / "source.mp4"
    source.write_bytes(DATA)
    original = Path.stat

    def checked(path, *args, **kwargs):
        assert "example.invalid" not in str(path)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", checked)
    with pytest.raises(ValueError, match="local source"):
        register(tmp_path, account, network, "0" * 64)
    with pytest.raises(ValueError, match="local delivery"):
        register(network, account, source, "0" * 64)


def test_offline_registration_and_single_sample_displacement(settings, tmp_path):
    pytest.importorskip("av")
    pytest.importorskip("numpy")
    from factory.backend.core import ffmpeg as ff
    from factory.backend.pipeline.register_stems import register
    from tests.test_pipeline_prepare import tools_or_skip

    tools = tools_or_skip(settings)
    store = MediaPaths(settings.media_dir)
    owner = new_ulid()
    n = 12000

    def encode(output, samples, *, video=False):
        pcm = tmp_path / "input.raw"
        pcm.write_bytes(b"".join(struct.pack("<ii", x << 8, -x << 8) for x in samples))
        picture = ["-f", "lavfi", "-i", "color=s=128x72:r=24:d=0.25", "-c:v", "libx264",
                   "-map", "1:v:0", "-map", "0:a:0", "-strict", "-2"] if video else []
        result = ff.run(tools.ffmpeg, ["-v", "error", "-nostdin", "-y", "-f", "s32le", "-ar", "48000",
                                      "-ac", "2", "-i", str(pcm), *picture, "-c:a", "flac",
                                      "-sample_fmt", "s32", str(output)], timeout=30)
        assert result.ok, result.stderr

    tracks = {r: [(i % p) * 100 for i in range(n)] for r, p in zip(so.ROLES, (19, 53, 73))}
    source = tmp_path / "source.mp4"
    encode(source, map(sum, zip(*tracks.values())), video=True)
    b = so.Bundle(store, owner, digest(source.read_bytes()))
    manifest = b.file("origin.json")
    manifest.parent.mkdir(parents=True)

    def issue():
        doc = {"profile": "linear-flac-48000-stereo-v1", "issuer": "fixture", "export_id": "sample",
               "source_sha256": b.sha, "samples": n,
               "tracks": {r: digest(b.file(r + ".flac").read_bytes()) for r in tracks}}
        manifest.write_bytes(json.dumps(doc).encode())
        return digest(manifest.read_bytes())

    for role, samples in tracks.items():
        encode(b.file(role + ".flac"), samples)
    pin = issue()
    encode(b.file("dialogue.flac"), [0] + tracks["dialogue"][:-1])
    with pytest.raises(ValueError, match="digest"):
        register(store.root, owner, source, pin)
    with pytest.raises(ValueError, match="non-additive"):
        register(store.root, owner, source, issue())
    assert not b.approval.exists()
    encode(b.file("dialogue.flac"), tracks["dialogue"])
    assert issue() == pin
    assert register(store.root, owner, source, pin).max_error_lsb24 == 0
    assert so.check_import(store, owner, b.sha, source)["status"] == "RECORDED"
    with pytest.raises(FileExistsError):
        register(store.root, owner, source, pin)
