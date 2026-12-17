"""S1.1b: local source upload and finalize (S1 plan §4, §6; PD-LOCALRIGHTS, PD-RIGHTSEVIDENCE; G5, N5)."""

from __future__ import annotations

import hashlib
import os
import socket
import sys
import threading
import time
from pathlib import Path

import psutil
import pytest
from tests.loopback_client import TestClient
from sqlalchemy import select, text

from factory.backend.api.app import create_app
from factory.backend.core import atomic
from factory.backend.core.atomic import move_no_overwrite
from factory.backend.database.base import make_engine, make_session_factory
from factory.backend.database.models import Account, Artifact, AuditLog, Job, PipelineRun
from tests.activation_helpers import activation_settings
from factory.backend.pipeline import ingest
from factory.backend.pipeline.storage import MediaPaths, UnsafePath, read_manifest
from factory.backend.services.config_service import seed_from_files

UI = {"X-Factory-Request": "1"}
RAW = {**UI, "Content-Type": "application/octet-stream"}
OWN = {"class": "OWN", "basis": "I recorded this myself"}
DATA = b"\x00\x01fake video bytes " * 4096


# -- fixtures and helpers --------------------------------------------------------------------------


@pytest.fixture
def app_settings(migrated, tmp_path):
    engine = make_engine(migrated.db_url)
    with make_session_factory(engine).begin() as session:
        seed_from_files(session, migrated.configs_dir)
    engine.dispose()
    return activation_settings(migrated, tmp_path / "activation").model_copy(
        update={"disk_warning_gb": 0.0, "disk_critical_gb": 0.0})


@pytest.fixture
def client(app_settings, tmp_path):
    with TestClient(create_app(app_settings, ui_dir=tmp_path / "no-ui")) as c:
        yield c


@pytest.fixture
def engine(app_settings):
    eng = make_engine(app_settings.db_url)
    yield eng
    eng.dispose()


def paths(settings) -> MediaPaths:
    return MediaPaths(settings.media_dir)


def account_id(engine, slug: str) -> str:
    with engine.connect() as c:
        return c.execute(select(Account.id).where(Account.slug == slug)).scalar_one()


def reserve(client, data: bytes = DATA, *, slug: str = "gaming", name: str | None = "talk.mp4") -> str:
    r = client.post(f"/api/accounts/{slug}/pipeline-runs/uploads", headers=UI, json={"size": len(data), "name": name})
    assert r.status_code == 201, r.text
    return r.json()["upload_id"]


def put(client, upload_id: str, data: bytes = DATA, *, slug: str = "gaming"):
    return client.put(f"/api/accounts/{slug}/pipeline-runs/uploads/{upload_id}", headers=RAW, content=data)


def staged_upload(client, data: bytes = DATA, *, slug: str = "gaming", name: str | None = "talk.mp4") -> str:
    upload_id = reserve(client, data, slug=slug, name=name)
    r = put(client, upload_id, data, slug=slug)
    assert r.status_code == 200, r.text
    return upload_id


def finalize(client, upload_id: str, rights=OWN, *, slug: str = "gaming", key: str | None = None, **extra):
    return client.post(f"/api/accounts/{slug}/pipeline-runs", headers={**UI, "Idempotency-Key": key or f"k-{upload_id}"},
                       json={"upload_id": upload_id, "rights": rights, **extra})


def rows(engine, model, *where):
    with engine.connect() as c:
        return [dict(r) for r in c.execute(select(model.__table__).where(*where)).mappings()]


def source_file(settings, engine, artifact_id: str) -> Path:
    art = rows(engine, Artifact, Artifact.id == artifact_id)[0]
    return paths(settings).resolve_rel(art["account_id"], art["rel_path"])


# -- 1-3. upload + finalize; exact sha256; immutable SOURCE_LOCAL artifact ---------------------------


def test_upload_and_finalize_create_one_source_artifact_and_one_queued_run(client, app_settings, engine):
    upload_id = reserve(client)
    r = put(client, upload_id)
    assert r.status_code == 200
    assert r.json() == {"upload_id": upload_id, "sha256": hashlib.sha256(DATA).hexdigest(), "size": len(DATA),
                        "duplicate": None}
    r = finalize(client, upload_id, title="My talk", candidates=4)
    assert r.status_code == 201, r.text
    run = r.json()
    assert run["state"] == "QUEUED" and run["title"] == "My talk" and run["requested_candidates"] == 4
    assert run["source_artifact_id"] == upload_id and run["source_upload_id"] == upload_id
    assert run["rights_snapshot"] == {"class": "OWN", "version": 1}
    assert not run["duplicate_source"] and not run["source_restored"]
    assert "rel_path" not in str(run) and "staging" not in str(run)          # no filesystem paths in the API

    [art] = rows(engine, Artifact, Artifact.id == upload_id)
    assert art["artifact_class"] == "SOURCE_LOCAL" and art["state"] == "COMPLETE"
    assert art["sha256"] == hashlib.sha256(DATA).hexdigest() and art["size_bytes"] == len(DATA)
    assert art["rel_path"] == f"src/{upload_id}.mp4" and art["original_name"] == "talk.mp4"
    assert art["rights_class"] == "OWN" and art["rights_basis"] == OWN["basis"] and art["rights_version"] == 1
    assert art["rights_attested_by"] == "ui" and art["pipeline_run_id"] is None
    stored = source_file(app_settings, engine, upload_id)
    assert stored.read_bytes() == DATA
    acc = account_id(engine, "gaming")
    assert not paths(app_settings).staged(acc, upload_id).exists()
    assert read_manifest(paths(app_settings).manifest(acc, upload_id)).state == "FINALIZED"
    [pr] = rows(engine, PipelineRun, PipelineRun.id == run["id"])
    [job] = rows(engine, Job)
    assert pr["current_job_id"] == job["id"] and job["stage"] == "s1.prepare"
    assert job["state"] == "QUEUED" and job["resource_class"] == "CPU"
    assert job["account_id"] == acc and job["pipeline_id"] == pr["id"]
    assert job["payload"] == {"run_id": pr["id"], "account_id": acc, "generation": 0}
    assert job["idempotency_key"] == f"s1:prepare:{pr['id']}:g0"
    actions = {r["action"] for r in rows(engine, AuditLog)}
    assert {"rights.attested", "pipeline_run.created"} <= actions


def test_the_title_defaults_to_the_file_name_and_candidates_to_five(client):
    run = finalize(client, staged_upload(client, name="Interview 2026.mp4")).json()
    assert run["title"] == "Interview 2026" and run["requested_candidates"] == 5


# -- 4/8. idempotent finalize; duplicate source_upload_id ---------------------------------------------


def test_repeated_finalize_with_the_same_key_returns_the_same_run(client, engine):
    upload_id = staged_upload(client)
    first = finalize(client, upload_id, key="same-key-1")
    again = finalize(client, upload_id, key="same-key-1")
    assert first.status_code == 201 and again.status_code == 200
    assert again.json()["id"] == first.json()["id"] and again.json()["replayed"] is True
    assert len(rows(engine, PipelineRun)) == 1 and len(rows(engine, Artifact)) == 1


def test_a_second_finalize_of_one_upload_is_refused(client, engine):
    upload_id = staged_upload(client)
    run_id = finalize(client, upload_id, key="key-one-1").json()["id"]
    r = finalize(client, upload_id, key="key-two-2")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "UPLOAD_ALREADY_FINALIZED"
    assert r.json()["detail"]["run_id"] == run_id
    r = finalize(client, upload_id, key="key-one-1", title="different body")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert len(rows(engine, PipelineRun)) == 1


def test_finalize_needs_an_idempotency_key(client):
    upload_id = staged_upload(client)
    r = client.post("/api/accounts/gaming/pipeline-runs", headers=UI, json={"upload_id": upload_id, "rights": OWN})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "IDEMPOTENCY_KEY_REQUIRED"


# -- 5. concurrent duplicate finalize (service level, real threads) ----------------------------------


def _finalize_call(settings, engine, upload_id, key):
    return ingest.finalize(engine, paths(settings), settings=settings, account_id=account_id(engine, "gaming"), upload_id=upload_id,
                           client_request_id=key, rights=ingest.check_attestation("OWN", "mine", None), title=None,
                           candidates=None, actor="ui", staging_ttl_s=settings.staging_ttl_s,
                           finalize_margin_s=settings.staging_finalize_margin_s)


@pytest.mark.parametrize("same_key", [True, False])
def test_concurrent_finalize_of_one_upload_creates_one_source_and_one_run(client, app_settings, engine, same_key):
    upload_id = staged_upload(client)
    keys = ["race-key-1", "race-key-1"] if same_key else ["race-key-1", "race-key-2"]
    results: list[object] = [None, None]
    barrier = threading.Barrier(2)

    def go(i):
        barrier.wait()
        try:
            results[i] = _finalize_call(app_settings, engine, upload_id, keys[i])
        except ingest.IngestError as exc:
            results[i] = exc

    threads = [threading.Thread(target=go, args=(i,)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert len(rows(engine, Job)) == 1
    runs = [r for r in results if isinstance(r, dict)]
    errors = [r for r in results if isinstance(r, ingest.IngestError)]
    assert len(rows(engine, PipelineRun)) == 1 and len(rows(engine, Artifact)) == 1
    if same_key:
        assert len(runs) == 2 and runs[0]["id"] == runs[1]["id"]
    else:
        assert len(runs) == 1 and [e.code for e in errors] == ["UPLOAD_ALREADY_FINALIZED"]
    assert source_file(app_settings, engine, upload_id).read_bytes() == DATA


# -- 6. the same bytes in two uploads: confirm current rights only (plan O4) -------------------------


def test_identical_bytes_reuse_the_existing_source_by_confirming_its_rights(client, app_settings, engine):
    first = staged_upload(client)
    finalize(client, first)
    second = reserve(client)
    r = put(client, second)
    dup = r.json()["duplicate"]
    assert dup["artifact_id"] == first and dup["current_rights"] == {"class": "OWN", "version": 1}
    assert len(dup["runs"]) == 1
    r = finalize(client, second, {"class": "LICENSED", "basis": "x", "evidence_note": "y"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "RIGHTS_CHANGE_NOT_AVAILABLE"
    r = finalize(client, second, {"confirm_current": True, "expected_rights_version": 7})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "RIGHTS_VERSION_CONFLICT"
    r = finalize(client, second, {"confirm_current": True, "expected_rights_version": 1})
    assert r.status_code == 201, r.text
    run = r.json()
    assert run["source_artifact_id"] == first and run["duplicate_source"] and run["rights_snapshot"]["version"] == 2
    sources = rows(engine, Artifact, Artifact.artifact_class == "SOURCE_LOCAL")
    assert len(sources) == 1 and sources[0]["rights_version"] == 2 and sources[0]["rights_class"] == "OWN"
    assert not paths(app_settings).staged(account_id(engine, "gaming"), second).exists()   # duplicate bytes removed
    assert "rights.confirmed" in {r["action"] for r in rows(engine, AuditLog)}


def test_confirming_a_new_file_is_refused(client):
    r = finalize(client, staged_upload(client), {"confirm_current": True, "expected_rights_version": 1})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "NOTHING_TO_CONFIRM"


def test_identical_new_files_finalized_concurrently_keep_one_source_and_the_loser_can_confirm(
        client, app_settings, engine):
    """The race the partial unique index decides: B's lookup ran before A committed."""
    a, b = staged_upload(client), staged_upload(client)
    acc = account_id(engine, "gaming")
    finalize(client, a)
    manifest_b = read_manifest(paths(app_settings).manifest(acc, b))
    with pytest.raises(ingest.IngestError) as err:
        ingest._finalize_new(engine, paths(app_settings), manifest_b, manifest_b.sha256,
                             ingest.check_attestation("OWN", "mine", None), None, 5, "key-b-race", "0" * 64, "ui",
                             ingest.utcnow(), rows(engine, PipelineRun)[0]["config_snapshot"])
    assert err.value.code == "DUPLICATE" and err.value.extra["artifact_id"] == a
    assert len(rows(engine, Artifact)) == 1
    assert source_file(app_settings, engine, a).read_bytes() == DATA            # the winner's file is untouched
    assert paths(app_settings).staged(acc, b).read_bytes() == DATA             # the loser's bytes went back
    r = finalize(client, b, {"confirm_current": True, "expected_rights_version": 1})
    assert r.status_code == 201 and r.json()["source_artifact_id"] == a


# -- 7/25. account scoping -------------------------------------------------------------------------


def test_uploads_belong_to_their_account(client, engine):
    upload_id = staged_upload(client, slug="gaming")
    assert finalize(client, upload_id, slug="food").status_code == 404
    assert client.delete(f"/api/accounts/food/pipeline-runs/uploads/{upload_id}", headers=UI).status_code == 404
    assert put(client, upload_id, slug="food").status_code == 404
    assert finalize(client, upload_id, slug="gaming").status_code == 201
    # the same bytes in another account are a separate source with their own attestation
    other = staged_upload(client, slug="food")
    r = finalize(client, other, slug="food")
    assert r.status_code == 201 and r.json()["duplicate_source"] is False
    assert len(rows(engine, Artifact, Artifact.artifact_class == "SOURCE_LOCAL")) == 2
    assert client.post("/api/accounts/nobody/pipeline-runs/uploads", headers=UI,
                       json={"size": 1}).status_code == 404


# -- 9-15. rights attestation ----------------------------------------------------------------------


def test_unknown_rights_are_accepted_without_basis_and_stay_unknown(client, engine):
    run = finalize(client, staged_upload(client), {"class": "UNKNOWN"}).json()
    assert run["rights_snapshot"] == {"class": "UNKNOWN", "version": 1}
    [art] = rows(engine, Artifact)
    assert art["rights_class"] == "UNKNOWN" and art["rights_basis"] is None and art["rights_evidence_note"] is None


def test_own_needs_a_basis_but_no_evidence(client):
    upload_id = staged_upload(client)
    r = finalize(client, upload_id, {"class": "OWN"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "RIGHTS_BASIS_REQUIRED"
    assert finalize(client, upload_id, {"class": "OWN", "basis": "my recording"}).status_code == 201


@pytest.mark.parametrize("rights_class", ["LICENSED", "PUBLIC_DOMAIN", "CREATIVE_COMMONS", "PARTNER"])
def test_external_classes_need_basis_and_evidence(client, engine, rights_class):
    upload_id = staged_upload(client)
    r = finalize(client, upload_id, {"class": rights_class, "basis": "licence"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "RIGHTS_EVIDENCE_REQUIRED"
    r = finalize(client, upload_id, {"class": rights_class, "evidence_note": "contract 12"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "RIGHTS_BASIS_REQUIRED"
    r = finalize(client, upload_id, {"class": rights_class, "basis": " licence ", "evidence_note": " contract 12 "})
    assert r.status_code == 201
    [art] = rows(engine, Artifact)
    assert art["rights_basis"] == "licence" and art["rights_evidence_note"] == "contract 12"


@pytest.mark.parametrize("rights", [
    {"class": "OWN", "basis": "   "},
    {"class": "OWN", "basis": "\t\r\n"},
    {"class": "LICENSED", "basis": "licence", "evidence_note": " \n "},
    {"class": "PARTNER", "basis": "\u00a0", "evidence_note": "deal"},
])
def test_whitespace_only_rights_text_is_refused(client, rights):
    r = finalize(client, staged_upload(client), rights)
    assert r.status_code == 422


@pytest.mark.parametrize("rights", [{"class": "PERMITTED", "basis": "x"}, {"class": "own", "basis": "x"},
                                    {"class": "OWN", "basis": "x", "approved": True}])
def test_unknown_rights_classes_and_fields_are_refused(client, rights):
    assert finalize(client, staged_upload(client), rights).status_code == 422


# -- 16/17. paths: no traversal, generated names only, never overwrite -------------------------------


def test_file_names_are_display_only_and_paths_stay_under_the_media_root(client, app_settings, engine):
    upload_id = staged_upload(client, name="..\\..\\..\\Windows\\evil.exe")
    run = finalize(client, upload_id).json()
    [art] = rows(engine, Artifact, Artifact.id == run["source_artifact_id"])
    assert art["rel_path"] == f"src/{upload_id}.bin"                         # not on the allowlist -> .bin
    assert art["original_name"] == "..\\..\\..\\Windows\\evil.exe"            # kept as inert display text
    stored = source_file(app_settings, engine, upload_id)
    assert stored.is_relative_to(app_settings.media_dir.resolve())
    p = paths(app_settings)
    acc = account_id(engine, "gaming")
    for bad in ("../x", "..\\x", "src/../../x", "/etc/passwd", "C:\\Windows\\x"):
        with pytest.raises(UnsafePath):
            p.resolve_rel(acc, bad)
    assert p.resolve_rel(acc, f"src/{upload_id}.bin") == stored
    for bad_id in ("..", "../../x", "a" * 26, ""):
        with pytest.raises(UnsafePath):
            p.manifest(acc, bad_id)
    before = sorted(str(f) for f in app_settings.data_dir.rglob("*"))
    r = client.put("/api/accounts/gaming/pipeline-runs/uploads/..%2F..%2Fx", headers=RAW, content=b"x")
    assert r.status_code in (404, 405, 422)                                    # never reaches the upload route
    assert sorted(str(f) for f in app_settings.data_dir.rglob("*") if "logs" not in str(f)) ==         [f for f in before if "logs" not in f]


SAFE_REL_PATHS = ["src/01M4ZG8QDKNNSSB0GQFWGQC7CV.mp4", "staging/01M4ZG8QDKNNSSB0GQFWGQC7CV.bin",
                  "src/01M4ZG8QDKNNSSB0GQFWGQC7CV.tar.gz", "runs/01M4ZG8QDKNNSSB0GQFWGQC7CV/..hidden.json"]
UNSAFE_REL_PATHS = ["../x", "..\\x", "src/../../x", "src\\..\\..\\x", "/etc/passwd", "C:\\Windows\\x",
                    "C:/Windows/x", "C:x", "\\\\server\\share\\x", "//server/share/x", "", ".", "..", "src/./x",
                    "src//x", "src/x/", "src/x.mp4:stream", "src/x\x00.mp4", "src/..", "a/../b"]


@pytest.mark.parametrize("rel_path", SAFE_REL_PATHS)
def test_safe_internal_paths_pass_on_every_host(app_settings, engine, rel_path):
    from factory.backend.pipeline.storage import check_rel_path

    assert check_rel_path(rel_path) == rel_path
    acc = account_id(engine, "gaming")
    resolved = paths(app_settings).resolve_rel(acc, rel_path)
    assert resolved.is_relative_to(paths(app_settings).account_dir(acc))


@pytest.mark.parametrize("rel_path", UNSAFE_REL_PATHS)
def test_unsafe_paths_of_either_grammar_are_refused_on_every_host(app_settings, engine, rel_path):
    from factory.backend.pipeline.storage import check_rel_path

    with pytest.raises(UnsafePath):                     # the lexical rule alone, independent of the host OS
        check_rel_path(rel_path)
    with pytest.raises(UnsafePath):
        paths(app_settings).resolve_rel(account_id(engine, "gaming"), rel_path)


def test_an_existing_source_path_is_never_overwritten(client, app_settings, engine):
    upload_id = staged_upload(client)
    acc = account_id(engine, "gaming")
    blocker = paths(app_settings).resolve_rel(acc, f"src/{upload_id}.mp4")
    blocker.parent.mkdir(parents=True, exist_ok=True)
    blocker.write_bytes(b"someone else's bytes")
    r = finalize(client, upload_id)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "SOURCE_PATH_CONFLICT"
    assert blocker.read_bytes() == b"someone else's bytes"
    assert rows(engine, Artifact) == []


# -- move_no_overwrite (plan R6-4) ------------------------------------------------------------------


def test_move_no_overwrite_moves_and_refuses_an_existing_destination(tmp_path):
    src, dst = tmp_path / "a", tmp_path / "b"
    src.write_bytes(b"new")
    move_no_overwrite(src, dst)
    assert dst.read_bytes() == b"new" and not src.exists()
    src.write_bytes(b"newer")
    with pytest.raises(FileExistsError):
        move_no_overwrite(src, dst)
    assert dst.read_bytes() == b"new" and src.read_bytes() == b"newer"


def test_move_no_overwrite_retries_transient_permission_errors_then_gives_up(tmp_path, monkeypatch):
    src, dst = tmp_path / "a", tmp_path / "b"
    src.write_bytes(b"x")
    real = os.rename if os.name == "nt" else os.link
    calls = {"n": 0}

    def flaky(a, b):
        calls["n"] += 1
        if calls["n"] < 3:
            raise PermissionError(13, "The process cannot access the file", None, 32)
        return real(a, b)

    monkeypatch.setattr(atomic.os, "rename" if os.name == "nt" else "link", flaky)
    move_no_overwrite(src, dst, delay_s=0)
    assert calls["n"] == 3 and dst.read_bytes() == b"x"

    src2, dst2 = tmp_path / "c", tmp_path / "d"
    src2.write_bytes(b"y")
    calls["n"] = -100                                                      # always locked
    with pytest.raises(PermissionError):
        move_no_overwrite(src2, dst2, attempts=4, delay_s=0)
    assert src2.read_bytes() == b"y" and not dst2.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="a real sharing violation needs Windows")
def test_move_no_overwrite_waits_out_a_real_windows_sharing_violation(tmp_path):
    import ctypes
    from ctypes import wintypes

    src, dst = tmp_path / "locked.bin", tmp_path / "moved.bin"
    src.write_bytes(b"z")
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    handle = k32.CreateFileW(str(src), 0x80000000, 0x1, None, 3, 0x80, None)   # read, FILE_SHARE_READ only
    assert handle and handle != wintypes.HANDLE(-1).value
    threading.Timer(0.5, lambda: k32.CloseHandle(handle)).start()
    move_no_overwrite(src, dst, attempts=10, delay_s=0.1)                      # WinError 32 until released
    assert dst.read_bytes() == b"z"


# -- 18. a locked source file at finalize: retryable, nothing committed ----------------------------


def test_a_locked_file_at_finalize_is_retryable_and_commits_nothing(client, engine, monkeypatch):
    upload_id = staged_upload(client)

    def locked(*_a, **_k):
        raise PermissionError(13, "locked", None, 32)

    monkeypatch.setattr(ingest, "move_no_overwrite", locked)
    r = finalize(client, upload_id)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "FILE_LOCKED"
    assert rows(engine, Artifact) == [] and rows(engine, PipelineRun) == []
    monkeypatch.undo()
    assert finalize(client, upload_id).status_code == 201


def test_finalize_recovers_after_a_crash_between_the_move_and_the_commit(client, app_settings, engine):
    upload_id = staged_upload(client)
    acc, p = account_id(engine, "gaming"), paths(app_settings)
    dst = p.resolve_rel(acc, f"src/{upload_id}.mp4")
    dst.parent.mkdir(parents=True, exist_ok=True)
    move_no_overwrite(p.staged(acc, upload_id), dst)                           # the move happened, no commit
    r = finalize(client, upload_id)
    assert r.status_code == 201 and dst.read_bytes() == DATA


# -- 19-21. cancel (plan N5) -----------------------------------------------------------------------


def test_cancel_discards_a_staged_upload_and_is_idempotent(client, app_settings, engine):
    upload_id = staged_upload(client)
    acc, p = account_id(engine, "gaming"), paths(app_settings)
    url = f"/api/accounts/gaming/pipeline-runs/uploads/{upload_id}"
    r = client.delete(url, headers=UI)
    assert r.status_code == 200 and r.json() == {"upload_id": upload_id, "state": "FAILED"}
    assert not p.staged(acc, upload_id).exists() and not p.part(acc, upload_id).exists()
    assert read_manifest(p.manifest(acc, upload_id)).state == "FAILED"
    assert client.delete(url, headers=UI).status_code == 200                    # again: same answer
    r = finalize(client, upload_id)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "UPLOAD_NOT_STAGED"
    assert rows(engine, PipelineRun) == []


def test_cancel_of_a_reserved_upload_and_with_its_staged_file_already_gone(client, app_settings, engine):
    reserved = reserve(client)
    assert client.delete(f"/api/accounts/gaming/pipeline-runs/uploads/{reserved}", headers=UI).status_code == 200
    staged = staged_upload(client)
    acc, p = account_id(engine, "gaming"), paths(app_settings)
    p.staged(acc, staged).unlink()
    assert client.delete(f"/api/accounts/gaming/pipeline-runs/uploads/{staged}", headers=UI).status_code == 200
    other = staged_upload(client)                                                # untouched by the others
    assert p.staged(acc, other).exists()
    assert finalize(client, other).status_code == 201


def test_cancel_after_finalize_never_deletes_the_source(client, app_settings, engine):
    upload_id = staged_upload(client)
    run_id = finalize(client, upload_id).json()["id"]
    r = client.delete(f"/api/accounts/gaming/pipeline-runs/uploads/{upload_id}", headers=UI)
    assert r.status_code == 409 and r.json()["detail"] == {
        "code": "UPLOAD_ALREADY_FINALIZED", "message": "This upload already started processing.", "run_id": run_id}
    assert source_file(app_settings, engine, upload_id).read_bytes() == DATA
    # even if the manifest was lost or never marked FINALIZED, the database decides
    acc, p = account_id(engine, "gaming"), paths(app_settings)
    p.manifest(acc, upload_id).unlink()
    assert client.delete(f"/api/accounts/gaming/pipeline-runs/uploads/{upload_id}", headers=UI).status_code == 409
    assert source_file(app_settings, engine, upload_id).read_bytes() == DATA


# -- 22/23. G5: a source row whose file is gone is restored by identical bytes ----------------------


def test_identical_bytes_restore_a_missing_source_file_without_changing_its_rights(client, app_settings, engine):
    first = staged_upload(client)
    finalize(client, first, {"class": "LICENSED", "basis": "licence", "evidence_note": "contract 7"})
    [before] = rows(engine, Artifact)
    lost = source_file(app_settings, engine, first)
    lost.unlink()
    second = reserve(client)
    assert put(client, second).json()["duplicate"]["artifact_id"] == first
    r = finalize(client, second, {"confirm_current": True, "expected_rights_version": 1})
    assert r.status_code == 201, r.text
    assert r.json()["source_restored"] is True and r.json()["source_artifact_id"] == first
    assert lost.read_bytes() == DATA and hashlib.sha256(lost.read_bytes()).hexdigest() == before["sha256"]
    [after] = rows(engine, Artifact)
    assert after["id"] == before["id"] and after["rel_path"] == before["rel_path"]
    for column in ("rights_class", "rights_basis", "rights_evidence_note", "sha256", "size_bytes", "state"):
        assert after[column] == before[column], column
    assert after["rights_version"] == 2                                           # the explicit confirmation only
    restored = [a for a in rows(engine, AuditLog) if a["action"] == "source.restored"]
    assert len(restored) == 1 and restored[0]["entity_id"] == first and restored[0]["detail"]["upload_id"] == second
    assert len(rows(engine, Artifact, Artifact.artifact_class == "SOURCE_LOCAL")) == 1


def test_a_missing_source_without_restorable_bytes_is_reported(client, app_settings, engine):
    first = staged_upload(client)
    finalize(client, first)
    source_file(app_settings, engine, first).unlink()
    second = staged_upload(client)
    paths(app_settings).staged(account_id(engine, "gaming"), second).unlink()
    r = finalize(client, second, {"confirm_current": True, "expected_rights_version": 1})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "SOURCE_MISSING"


# -- 24. malformed and empty uploads ---------------------------------------------------------------


def test_malformed_uploads_are_refused_and_failed_uploads_are_terminal(client, app_settings, engine):
    r = client.post("/api/accounts/gaming/pipeline-runs/uploads", headers=UI, json={"size": 0})
    assert r.status_code == 422
    upload_id = reserve(client)
    r = client.put(f"/api/accounts/gaming/pipeline-runs/uploads/{upload_id}", headers={**UI, "Content-Type": "video/mp4"},
                   content=DATA)
    assert r.status_code == 415
    r = put(client, upload_id, DATA[:-1])                                         # fewer bytes than reserved
    assert r.status_code == 400 and r.json()["detail"]["code"] == "UPLOAD_SIZE_MISMATCH"
    acc, p = account_id(engine, "gaming"), paths(app_settings)
    assert read_manifest(p.manifest(acc, upload_id)).state == "FAILED" and not p.part(acc, upload_id).exists()
    assert put(client, upload_id).status_code == 409                             # FAILED is terminal
    staged = staged_upload(client)
    r = put(client, staged)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "UPLOAD_NOT_RESERVED"   # never overwritten
    r = finalize(client, reserve(client))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "UPLOAD_NOT_STAGED"
    r = finalize(client, "0" * 26)
    assert r.status_code == 404


def test_size_limit_and_expired_uploads(client, app_settings, engine, monkeypatch):
    client.app.state.settings = app_settings.model_copy(update={"upload_max_bytes": 10})
    r = client.post("/api/accounts/gaming/pipeline-runs/uploads", headers=UI, json={"size": 11})
    assert r.status_code == 413 and r.json()["detail"]["code"] == "UPLOAD_TOO_LARGE"
    client.app.state.settings = app_settings.model_copy(update={"staging_ttl_s": 1.0,
                                                                "staging_finalize_margin_s": 0.0})
    upload_id = staged_upload(client)
    time.sleep(1.1)
    r = finalize(client, upload_id)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "UPLOAD_EXPIRED"


def test_a_leftover_part_file_fails_the_upload(client, app_settings, engine):
    upload_id = reserve(client)
    acc, p = account_id(engine, "gaming"), paths(app_settings)
    p.part(acc, upload_id).write_bytes(b"half")                                  # a transfer that died
    r = put(client, upload_id)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "UPLOAD_FAILED"
    assert read_manifest(p.manifest(acc, upload_id)).state == "FAILED"


# -- the upload body is streamed, not buffered (plan §6.2 step 3) ------------------------------------


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_a_large_upload_streams_through_the_middleware_without_buffering(app_settings, tmp_path):
    import httpx
    import uvicorn

    size, chunk = 256 * 1024 * 1024, b"\x5a" * (1024 * 1024)
    port = _free_port()
    # The real authority guard must see the listener's ephemeral port, just as on desktop.
    local = app_settings.model_copy(update={"host": "127.0.0.1", "port": port, "ui_dev_port": 0})
    app = create_app(local, ui_dir=tmp_path / "no-ui")
    server = uvicorn.Server(uvicorn.Config(app, host=local.host, port=local.port, log_level="error", lifespan="on"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    proc, peak, stop = psutil.Process(), [0], threading.Event()

    def sample():
        while not stop.is_set():
            peak[0] = max(peak[0], proc.memory_info().rss)
            time.sleep(0.02)

    try:
        base = f"http://127.0.0.1:{port}/api/accounts/gaming/pipeline-runs/uploads"
        with httpx.Client(timeout=120, trust_env=False) as http:
            reservation = http.post(base, headers=UI, json={"size": size, "name": "big.mp4"})
            assert reservation.status_code == 201, reservation.text
            upload_id = reservation.json()["upload_id"]
            start = proc.memory_info().rss
            sampler = threading.Thread(target=sample, daemon=True)
            sampler.start()
            r = http.put(f"{base}/{upload_id}", headers={**RAW, "Content-Length": str(size)},
                         content=(chunk for _ in range(size // len(chunk))))
            stop.set()
            sampler.join()
        assert r.status_code == 200, r.text
        assert r.json()["sha256"] == hashlib.sha256(chunk * (size // len(chunk))).hexdigest()
        assert peak[0] - start < 96 * 1024 * 1024, f"memory grew by {(peak[0] - start) // 2**20} MiB"
    finally:
        server.should_exit = True
        thread.join(10)


# -- review fixes ---------------------------------------------------------------------------------


def test_abandoned_reservations_stop_blocking_the_disk_check_at_the_ttl(app_settings, engine, monkeypatch):
    from collections import namedtuple
    from datetime import timedelta

    from factory.backend.pipeline.storage import Manifest, write_manifest

    gib = 1024**3
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(ingest.shutil, "disk_usage", lambda _p: usage(200 * gib, 100 * gib, 100 * gib))
    p, acc = paths(app_settings), account_id(engine, "gaming")
    old = ingest.utcnow() - timedelta(days=30)
    write_manifest(p.manifest(acc, "0" * 26), Manifest(upload_id="0" * 26, account_id=acc, state="RESERVED",
                                                      size=40 * gib, original_name=None, ext=".bin",
                                                      created_at=old.isoformat()))
    kwargs = dict(account_id=acc, name="x.mp4", max_bytes=100 * gib, disk_critical_gb=0.0,
                  staging_ttl_s=app_settings.staging_ttl_s)
    assert ingest.reserve(p, size=45 * gib, **kwargs)["state"] == "RESERVED"      # the stale 40 GiB is ignored
    with pytest.raises(ingest.IngestError) as err:                                  # the fresh 45 GiB counts
        ingest.reserve(p, size=45 * gib, **kwargs)
    assert err.value.code == "DISK_INSUFFICIENT"


def test_a_corrupted_stored_source_of_the_same_size_is_detected_and_the_new_copy_kept(client, app_settings, engine):
    first = staged_upload(client)
    finalize(client, first)
    stored = source_file(app_settings, engine, first)
    stored.write_bytes(b"\xff" * len(DATA))                                     # same size, other bytes
    second = staged_upload(client)
    r = finalize(client, second, {"confirm_current": True, "expected_rights_version": 1})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "SOURCE_CORRUPTED"
    assert paths(app_settings).staged(account_id(engine, "gaming"), second).read_bytes() == DATA
    assert len(rows(engine, PipelineRun)) == 1 and rows(engine, Artifact)[0]["rights_version"] == 1


def test_a_confirmation_without_the_shown_version_gets_the_current_attestation(client):
    first = staged_upload(client)
    finalize(client, first)
    r = finalize(client, staged_upload(client), {"confirm_current": True})
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "DUPLICATE" and r.json()["detail"]["artifact_id"] == first
    assert r.json()["detail"]["current_rights"] == {"class": "OWN", "version": 1}


def test_the_confirmation_refuses_a_source_that_left_complete(client, app_settings, engine):
    first = staged_upload(client)
    finalize(client, first)
    second = staged_upload(client)
    [source] = rows(engine, Artifact)
    with engine.begin() as c:
        c.execute(text("UPDATE artifacts SET state = 'FAILED' WHERE id = :id"), {"id": first})
    manifest = read_manifest(paths(app_settings).manifest(account_id(engine, "gaming"), second))
    with pytest.raises(ingest.IngestError) as err:
        ingest._finalize_existing(engine, paths(app_settings), manifest, source, ingest.ConfirmCurrent(1), None, 5,
                                  "key-stale-1", "0" * 64, "ui", ingest.utcnow(),
                                  rows(engine, PipelineRun)[0]["config_snapshot"])
    assert err.value.code == "SOURCE_MISSING" and len(rows(engine, PipelineRun)) == 1


def test_a_refusal_restores_staging_copy_and_preserves_source_bytes(client, app_settings, engine):
    a = staged_upload(client)
    finalize(client, a, key="shared-key-1")
    b = staged_upload(client, DATA + b"other")
    acc, p = account_id(engine, "gaming"), paths(app_settings)
    manifest = read_manifest(p.manifest(acc, b))
    with pytest.raises(ingest.IngestError) as err:                                  # same key, another request
        ingest._finalize_new(engine, p, manifest, manifest.sha256, ingest.check_attestation("OWN", "mine", None),
                             None, 5, "shared-key-1", "f" * 64, "ui", ingest.utcnow(),
                             rows(engine, PipelineRun)[0]["config_snapshot"])
    assert err.value.code == "IDEMPOTENCY_KEY_REUSED"
    assert p.staged(acc, b).read_bytes() == DATA + b"other"
    assert p.resolve_rel(acc, f"src/{b}.mp4").read_bytes() == DATA + b"other"
    assert finalize(client, b, key="fresh-key-2").status_code == 201


def test_a_locked_duplicate_copy_after_commit_does_not_fail_the_committed_run(client, app_settings, engine,
                                                                              monkeypatch):
    import pathlib

    finalize(client, staged_upload(client))
    second = staged_upload(client)
    real_unlink = pathlib.Path.unlink

    def locked_bin(self, *args, **kwargs):
        if self.suffix == ".bin" and self.parent.name == "staging":
            raise PermissionError(13, "locked", None, 32)
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(pathlib.Path, "unlink", locked_bin)
    r = finalize(client, second, {"confirm_current": True, "expected_rights_version": 1})
    assert r.status_code == 201 and r.json()["duplicate_source"]
    monkeypatch.undo()
    assert finalize(client, second, {"confirm_current": True, "expected_rights_version": 1}).status_code == 200


def test_a_restore_is_audited_once_even_when_the_first_audit_and_the_run_fail(client, app_settings, engine,
                                                                              monkeypatch):
    first = staged_upload(client)
    finalize(client, first)
    source_file(app_settings, engine, first).unlink()
    second = staged_upload(client)
    real = ingest._audit_restore
    calls = {"n": 0}

    def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("database is locked")
        return real(*args, **kwargs)

    monkeypatch.setattr(ingest, "_audit_restore", flaky)
    r = finalize(client, second, {"confirm_current": True, "expected_rights_version": 9})   # restore, then refused
    assert r.status_code == 409 and r.json()["detail"]["code"] == "RIGHTS_VERSION_CONFLICT"
    assert source_file(app_settings, engine, first).read_bytes() == DATA
    assert [a for a in rows(engine, AuditLog) if a["action"] == "source.restored"] == []
    r = finalize(client, second, {"confirm_current": True, "expected_rights_version": 1}, key="retry-key-1")
    assert r.status_code == 201 and r.json()["source_restored"] is True
    restored = [a for a in rows(engine, AuditLog) if a["action"] == "source.restored"]
    assert len(restored) == 1 and restored[0]["detail"]["upload_id"] == second


def test_settings_refuse_a_finalize_margin_that_reaches_the_ttl(tmp_path):
    from pydantic import ValidationError

    from factory.backend.settings import Settings

    with pytest.raises(ValidationError, match="staging_finalize_margin_s"):
        Settings(data_dir=tmp_path, staging_ttl_s=3600, staging_finalize_margin_s=3600)


def test_upload_locks_are_dropped_after_use(client):
    upload_id = staged_upload(client)
    client.delete(f"/api/accounts/gaming/pipeline-runs/uploads/{upload_id}", headers=UI)
    finalize(client, staged_upload(client))
    assert client.app.state.upload_locks == {}
