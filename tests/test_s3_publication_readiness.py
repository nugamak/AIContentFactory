"""S3-A local preflight on an approved master. All media and account data are isolated test fixtures."""
import os

import pytest
from tests.loopback_client import TestClient
from master_helpers import UI, artifact_row, file_of, flip, item_row, render_ctx, render_jobs, rendered, request, run
from master_helpers import media as _media
from master_helpers import s2 as _s2
from master_helpers import short_version
from sqlalchemy import update
from test_pipeline_prepare import env as _prepare_env
from test_s2_approval import approve, decisions_of, refused

from factory.backend.api.app import create_app
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact
from factory.backend.jobs.queue import JobQueue
from factory.backend.pipeline import artifacts
from factory.backend.review import service

prepare_env, media, s2 = _prepare_env, _media, _s2


@pytest.fixture
def approved(s2):
    item = s2.items[0]
    version, subject = rendered(s2, item, framing="CENTER")
    approve(s2, item, version["id"], subject["id"])
    return item, version, subject


def check(s2, approved):
    item, version, subject = approved
    return service.publication_readiness(s2.engine, s2.paths, s2.account, item["id"],
                                         edit_version_id=version["id"], artifact_id=subject["id"])


def set_rights(s2, rights_class, basis, evidence):
    with write_transaction(s2.engine) as conn:
        conn.execute(update(Artifact).where(Artifact.id == s2.source_id).values(
            rights_class=rights_class, rights_basis=basis, rights_evidence_note=evidence,
            rights_version=Artifact.rights_version + 1))


def test_api_checks_the_exact_master_and_is_read_only(s2, approved, tmp_path):
    item, version, subject = approved
    before = item_row(s2, item["id"]), decisions_of(s2, item["id"]), render_jobs(s2)
    decision, = before[1]
    path = f"/api/accounts/gaming/content-items/{item['id']}/publication-readiness"
    body = {"edit_version_id": version["id"], "artifact_id": subject["id"]}
    with TestClient(create_app(s2.settings, ui_dir=tmp_path / "no-ui")) as client:
        assert client.post(path, json=body).status_code == 403
        assert client.post(path, headers=UI, json={"artifact_id": subject["id"]}).status_code == 422
        for _ in range(2):
            response = client.post(path, headers=UI, json=body)
            assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
            assert response.json() == {
                "ready": True, "content_item_id": item["id"], "edit_version_id": version["id"],
                "decision_id": decision["id"], "artifact_id": subject["id"], "sha256": subject["sha256"],
                "source_artifact_id": s2.source_id, "rights_class": "OWN", "rights_version": 1}
        hidden = client.post(path.replace("/gaming/", "/food/"), headers=UI, json=body)
        assert hidden.status_code == 404 and hidden.json()["detail"]["code"] == "ITEM_NOT_FOUND"
        for artifact_id in (item["suggestion_preview_artifact_id"], s2.source_id):
            blocked = client.post(path, headers=UI, json={**body, "artifact_id": artifact_id})
            assert blocked.status_code == 409 and blocked.json()["detail"]["code"] == "APPROVAL_MISMATCH"
        wrong = client.post(path, headers=UI, json={**body, "edit_version_id": version["based_on_version_id"]})
        assert wrong.status_code == 409 and wrong.json()["detail"]["code"] == "VERSION_SUPERSEDED"
    assert before == (item_row(s2, item["id"]), decisions_of(s2, item["id"]), render_jobs(s2))


def test_captioned_master_has_its_own_readiness(s2, approved):
    item, plain_version, plain = approved
    limits = plain_version["payload"]["range"]
    captioned = service.create_version(
        s2.engine, s2.paths, s2.account, item["id"], client_request_id="captions-for-publication",
        expected_item_version=item_row(s2, item["id"])["version"], based_on_version_id=plain_version["id"],
        first_word=limits["first_word"], last_word=limits["last_word"], framing_policy="CENTER",
        captions_enabled=True)["version"]
    refused("VERSION_SUPERSEDED", check, s2, approved)
    request(s2, item, captioned["id"])
    ctx = render_ctx(s2)
    result = run(ctx)
    JobQueue(s2.engine).complete(ctx.lease, result)
    burned = artifact_row(s2, result["artifact_id"])
    refused("APPROVAL_REQUIRED", check, s2, (item, captioned, burned))
    approve(s2, item, captioned["id"], burned["id"])
    refused("APPROVAL_MISMATCH", check, s2, (item, captioned, plain))
    binding = check(s2, (item, captioned, burned))
    assert (binding["edit_version_id"], binding["artifact_id"], binding["sha256"]) == (
        captioned["id"], burned["id"], burned["sha256"])
    assert burned["sha256"] != plain["sha256"]


def test_processing_permission_alone_cannot_authorize_distribution(s2, approved):
    set_rights(s2, "OWN", "Clipping only", "Original grant")
    with write_transaction(s2.engine) as conn:
        conn.execute(update(Artifact).where(Artifact.id == s2.source_id).values(
            rights_attested_by="policy:permitted-original"))
    refused("RIGHTS_UNKNOWN", check, s2, approved)


def test_current_attestation_controls_readiness_instead_of_run_snapshot(s2, approved):
    item, _, _ = approved
    assert item["rights_class_snapshot"] == "OWN"
    set_rights(s2, "UNKNOWN", None, None)
    refused("RIGHTS_UNKNOWN", check, s2, approved)
    # A non-breaking space fits the SQLite length constraint, but is not an attestation.
    set_rights(s2, "OWN", "\u00a0", None)
    refused("RIGHTS_BASIS_REQUIRED", check, s2, approved)
    set_rights(s2, "LICENSED", "Distribution licence", "\u00a0")
    refused("RIGHTS_EVIDENCE_REQUIRED", check, s2, approved)
    for rights_class in ("LICENSED", "CREATIVE_COMMONS", "PUBLIC_DOMAIN", "PARTNER"):
        set_rights(s2, rights_class, "Distribution permitted", "Synthetic evidence note")
        binding = check(s2, approved)
        assert binding["rights_class"] == rights_class
        assert binding["rights_version"] == artifact_row(s2, s2.source_id)["rights_version"]
        assert "Synthetic evidence note" not in str(binding)
    with write_transaction(s2.engine) as conn:
        conn.execute(update(Artifact).where(Artifact.id == s2.source_id).values(rights_attested_by="\u00a0"))
    refused("RIGHTS_ATTESTATION_INCOMPLETE", check, s2, approved)


def test_master_bytes_are_checked_each_time_without_mutating_history(s2, approved):
    item, _, subject = approved
    before = decisions_of(s2, item["id"])
    path = file_of(s2, subject)
    assert check(s2, approved)["ready"]
    stat = path.stat()
    flip(path)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert (path.stat().st_size, path.stat().st_mtime_ns) == (stat.st_size, stat.st_mtime_ns)
    refused("RENDER_UNAVAILABLE", check, s2, approved)
    path.unlink()
    refused("RENDER_UNAVAILABLE", check, s2, approved)
    assert decisions_of(s2, item["id"]) == before
    assert artifact_row(s2, subject["id"]) == subject


@pytest.mark.parametrize(("change", "code"), [
    ("rights_unknown", "RIGHTS_UNKNOWN"), ("rights_reconfirmed", "READINESS_CHANGED"),
    ("new_edit", "VERSION_SUPERSEDED"), ("clear", "APPROVAL_REQUIRED"),
    ("reject", "APPROVAL_REQUIRED"), ("demote", "RENDER_UNAVAILABLE"),
    ("approve_again", "READINESS_CHANGED"),
])
def test_change_after_real_hash_is_seen_in_final_snapshot(s2, approved, monkeypatch, change, code):
    item, version, subject = approved
    verify = artifacts.verify_complete

    def change_after_hash(*args):
        assert verify(*args)
        # Remove this hook before a second real approval does its own G2.
        monkeypatch.setattr(artifacts, "verify_complete", verify)
        if change == "rights_unknown":
            set_rights(s2, "UNKNOWN", None, None)
        elif change == "rights_reconfirmed":
            set_rights(s2, "OWN", "Confirmed again", None)
        elif change == "new_edit":
            short_version(s2, item, words=6)
        elif change == "demote":
            with write_transaction(s2.engine) as conn:
                assert artifacts.demote_complete(conn, subject["id"])
        else:
            reject = change == "reject"
            service.review(s2.engine, s2.paths, s2.account, item["id"], decision="REJECTED" if reject else "CLEARED",
                           expected_item_version=item_row(s2, item["id"])["version"], edit_version_id=version["id"],
                           reason_code="WEAK_HOOK" if reject else None)
            if change == "approve_again":
                approve(s2, item, version["id"], subject["id"])
        return True

    monkeypatch.setattr(artifacts, "verify_complete", change_after_hash)
    refused(code, check, s2, approved)


def test_master_must_match_decision_digest_and_pass_qa(s2, approved):
    _, _, subject = approved
    with write_transaction(s2.engine) as conn:
        conn.execute(update(Artifact).where(Artifact.id == subject["id"]).values(sha256="d" * 64))
    refused("APPROVAL_MISMATCH", check, s2, approved)
    with write_transaction(s2.engine) as conn:
        conn.execute(update(Artifact).where(Artifact.id == subject["id"]).values(
            sha256=subject["sha256"], media_info={**subject["media_info"], "qa": {}}))
    refused("RENDER_MISMATCH", check, s2, approved)


def test_local_channel_binding_preserves_approved_master_and_creates_no_publication_work(s2, approved, tmp_path):
    from sqlalchemy import func, select

    from factory.backend.database.models import Job, Publication, QuotaLedgerEntry

    item = approved[0]

    def snapshot():
        with s2.engine.connect() as conn:
            assert conn.execute(select(Publication.id)).all() == []
            counts = tuple(conn.scalar(select(func.count()).select_from(table)) for table in (Job, QuotaLedgerEntry))
        return counts, item_row(s2, item["id"]), decisions_of(s2, item["id"]), check(s2, approved)

    before = snapshot()
    with TestClient(create_app(s2.settings, ui_dir=tmp_path / "no-ui")) as client:
        path = "/api/accounts/gaming/youtube-channels"
        for letter in ("a", "b"):
            response = client.post(path, headers=UI, json={"channel_id": "UC" + letter * 22})
            assert response.status_code == 200
        connection_id = response.json()["id"]
        assert client.put(f"{path}/{connection_id}/selection", headers=UI).status_code == 200
        assert client.get(path).status_code == 200
    assert snapshot() == before


def test_person_revokes_and_resolves_rights_for_same_approved_master(s2, approved, tmp_path):
    item, version, master = approved
    before = (item_row(s2, item["id"]), decisions_of(s2, item["id"]), render_jobs(s2))
    prepared = check(s2, approved)
    path = f"/api/accounts/gaming/source-artifacts/{s2.source_id}/rights"
    with TestClient(create_app(s2.settings, ui_dir=tmp_path / "empty")) as api:
        edit_path = f"/api/accounts/gaming/content-items/{item['id']}/edit"
        # Older callers could put a Windows or POSIX path into the display-name field.
        with write_transaction(s2.engine) as conn:
            conn.execute(update(Artifact).where(Artifact.id == s2.source_id).values(
                original_name=r"C:\fixture/private\studio.mp4"))
        assert api.get(edit_path).json()["source"] == {"id": s2.source_id, "name": "studio.mp4"}
        assert api.get(edit_path.replace("/gaming/", "/food/")).status_code == 404
        initial = api.get(path).json()
        assert initial["version"] == prepared["rights_version"] == 1
        revoked = api.put(path, headers=UI, json={"class": "UNKNOWN", "expected_rights_version": 1})
        assert revoked.status_code == 200 and revoked.json()["version"] == 2
        refused("RIGHTS_UNKNOWN", check, s2, approved)
        grant = {"class": "LICENSED", "basis": "Synthetic grant", "evidence_note": "Synthetic reference",
                 "expected_rights_version": 2}
        assert api.put(path, headers=UI, json=grant).status_code == 200
        assert api.get(path, params={"version": 1}).json() == initial
        assert api.get(path, params={"version": 2}).json() == revoked.json()
    current = check(s2, approved)
    assert current == {**prepared, "rights_class": "LICENSED", "rights_version": 3}
    assert current["edit_version_id"] == version["id"] and current["artifact_id"] == master["id"]
    assert before == (item_row(s2, item["id"]), decisions_of(s2, item["id"]), render_jobs(s2))
