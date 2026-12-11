"""A human can resolve rights for one local source without altering the original run or its jobs."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from alembic import command
from sqlalchemy import inspect, text

from factory.backend.database.migrate import alembic_config, current_revision, upgrade
from factory.backend.database.models import Artifact, AuditLog, Job, PipelineRun, SourceRightsHistory
from factory.backend.services import audit, source_rights
from test_pipeline_ingest import UI, account_id, app_settings, client, engine, finalize, rows, staged_upload


def source(client):
    source_id = staged_upload(client)
    result = finalize(client, source_id, rights={"class": "UNKNOWN", "basis": "Unresolved at import"})
    assert result.status_code == 201, result.text
    return source_id, f"/api/accounts/gaming/source-artifacts/{source_id}/rights"


def test_resolve_one_source_and_preserve_run_provenance(client, engine):
    source_id, path = source(client)
    runs = rows(engine, PipelineRun)
    jobs = rows(engine, Job)
    original = rows(engine, Artifact, Artifact.id == source_id)[0]
    r = client.get(path)
    assert r.status_code == 200, r.text
    assert r.json()["class"] == "UNKNOWN" and r.json()["version"] == 1
    assert r.headers["cache-control"] == "no-store"
    body = {"class": "LICENSED", "basis": "Limited synthetic grant", "evidence_note": "Fixture reference",
            "expected_rights_version": 1}
    assert client.get(path.replace("/gaming/", "/food/")).status_code == 404
    assert client.put(path.replace("/gaming/", "/food/"), headers=UI, json=body).status_code == 404
    assert client.put(path, json=body).status_code == 403
    for changes, code in [({"basis": " "}, "RIGHTS_BASIS_REQUIRED"), ({"evidence_note": " "}, "RIGHTS_EVIDENCE_REQUIRED")]:
        invalid = client.put(path, headers=UI, json={**body, **changes})
        assert invalid.status_code == 422 and invalid.json()["detail"]["code"] == code
    applied = client.put(path, headers=UI, json=body)
    assert applied.status_code == 200, applied.text
    record = applied.json()
    assert record["version"] == 2 and record["class"] == "LICENSED" and record["source_artifact_id"] == source_id
    assert record["attested_by"] == "ui" and record["attested_at"] and record["evidence_note"] == body["evidence_note"]
    assert client.get(path).json() == record
    stale = client.put(path, headers=UI, json=body)
    assert stale.status_code == 409 and stale.json()["detail"]["code"] == "RIGHTS_VERSION_CONFLICT"
    assert client.get(path).json() == record and rows(engine, PipelineRun) == runs and rows(engine, Job) == jobs
    current = rows(engine, Artifact, Artifact.id == source_id)[0]
    for name in ("sha256", "size_bytes", "rel_path", "producer", "account_id", "id", "state"):
        assert original[name] == current[name]
    changes = rows(engine, AuditLog, AuditLog.action == "rights.revised")
    assert len(changes) == 1 and changes[0]["entity_id"] == source_id
    assert body["evidence_note"] not in str(changes) and body["basis"] not in str(changes)


def test_two_different_attestations_cannot_win_the_same_rights_version(client):
    _, path = source(client)
    gate = Barrier(2, timeout=10)

    def revise(basis):
        gate.wait()
        return client.put(path, headers=UI, json={"class": "OWN", "basis": basis, "expected_rights_version": 1})

    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(pool.map(revise, ["Synthetic basis A", "Synthetic basis B"]))
    assert sorted(reply.status_code for reply in replies) == [200, 409]
    winner, = [reply.json() for reply in replies if reply.status_code == 200]
    assert client.get(path).json() == winner and winner["version"] == 2


def test_same_values_reconfirmation_and_history_are_distinct(client, engine):
    source_id, path = source(client)
    original = client.get(path).json()
    unchanged = {"class": original["class"], "basis": " " + original["basis"] + " ", "expected_rights_version": 1}
    assert client.put(path, headers=UI, json=unchanged).json() == original
    assert rows(engine, SourceRightsHistory) == []
    assert rows(engine, AuditLog, AuditLog.action == "rights.revised") == []
    second_upload = staged_upload(client)
    confirmation = {"confirm_current": True, "expected_rights_version": 1}
    assert finalize(client, second_upload, confirmation).status_code == 201
    assert finalize(client, second_upload, confirmation).status_code == 200
    assert client.get(path, params={"version": 1}).json() == original
    confirmed = client.get(path).json()
    assert confirmed["version"] == 2 and confirmed["basis"] == original["basis"]
    assert client.put(path, headers=UI, json=unchanged).status_code == 409
    response = client.put(path, headers=UI, json={"class": "OWN", "basis": "Fixture", "expected_rights_version": 2})
    assert response.status_code == 200 and response.json()["version"] == 3
    assert client.get(path, params={"version": 2}).json() == confirmed
    assert client.get(path.replace("/gaming/", "/food/"), params={"version": 1}).status_code == 404
    assert client.get(path, params={"version": 10}).json()["detail"]["code"] == "RIGHTS_VERSION_NOT_FOUND"
    assert sorted(row["rights_version"] for row in rows(engine, SourceRightsHistory)) == [1, 2]


def test_only_person_and_rollback_of_both_current_and_history(client, engine, monkeypatch):
    source_id, path = source(client)
    original = client.get(path).json()
    with pytest.raises(ValueError, match="only a person"):
        source_rights.revise(engine, account_id(engine, "gaming"), source_id, expected_version=1,
                             rights_class="OWN", basis="Fixture", evidence_note=None, actor="worker:test")
    record = audit.record

    def interrupt(*args, **kwargs):
        record(*args, **kwargs)
        raise RuntimeError("synthetic interruption after audit")

    with monkeypatch.context() as scoped:
        scoped.setattr(audit, "record", interrupt)
        with pytest.raises(RuntimeError, match="synthetic interruption"):
            client.put(path, headers=UI, json={"class": "OWN", "basis": "Fixture", "expected_rights_version": 1})
    assert client.get(path).json() == original and rows(engine, SourceRightsHistory) == []
    assert rows(engine, AuditLog, AuditLog.action == "rights.revised") == []


def test_upgrade_retains_legacy_current_without_inventing_old_evidence(client, engine, app_settings):
    source_id, path = source(client)
    config = alembic_config(app_settings.db_url)
    command.downgrade(config, "0010")
    # A pre-0011 source can already have multiple confirmations with no retained historical text.
    with engine.begin() as conn:
        conn.execute(text("UPDATE artifacts SET rights_version=4 WHERE id=:artifact"), {"artifact": source_id})
    before = rows(engine, Artifact)
    backup = upgrade(app_settings.db_url, app_settings.db_path, app_settings.backups_dir)
    assert backup and backup.is_file() and current_revision(app_settings.db_url) == "0024"
    assert rows(engine, Artifact) == before and rows(engine, SourceRightsHistory) == []
    baseline = client.get(path).json()
    assert baseline["version"] == 4 and baseline["basis"] == "Unresolved at import"
    assert client.get(path, params={"version": 3}).status_code == 404
    assert client.put(path, headers=UI, json={"class": "OWN", "basis": "Fixture", "expected_rights_version": 4}).status_code == 200
    with pytest.raises(RuntimeError, match="source rights history"):
        command.downgrade(config, "0010")
    assert current_revision(app_settings.db_url) == "0011"
    assert client.get(path, params={"version": 4}).json() == baseline
    assert len(rows(engine, SourceRightsHistory)) == 1
    foreign_key, = inspect(engine).get_foreign_keys("source_rights_history")
    assert foreign_key["referred_table"] == "artifacts" and foreign_key["options"]["ondelete"] == "RESTRICT"
