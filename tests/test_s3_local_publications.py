"""Offline preparation: real master bytes, SQLite transactions, isolated destinations; no Google."""
import socket
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from alembic import command
from tests.loopback_client import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from factory.backend.api.app import create_app
from factory.backend.database.base import write_transaction
from factory.backend.database.migrate import alembic_config, current_revision
from factory.backend.database.models import AuditLog, Job, Publication, QuotaLedgerEntry
from factory.backend.pipeline import artifacts
from factory.backend.review import service
from factory.backend.services import audit, youtube_channels
from master_helpers import UI, file_of, flip, item_row, short_version
from test_s3_publication_readiness import approved, check, media, prepare_env, s2, set_rights

A = "UC" + "a" * 22
B = "UC" + "b" * 22


@pytest.fixture
def scenario(s2, approved, tmp_path, monkeypatch):
    connect = socket.socket.connect

    def local_only(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6) and address[0] not in ("127.0.0.1", "::1"):
            pytest.fail("Local preparation attempted an external connection")
        return connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", local_only)
    item, version, master = approved
    first = youtube_channels.save_channel(s2.engine, "gaming", A)
    binding = check(s2, approved)
    path = (f"/api/accounts/gaming/content-items/{item['id']}/versions/{version['id']}"
            f"/publication-preparations/{first['id']}")
    body = {"artifact_id": master["id"], "decision_id": binding["decision_id"],
            "rights_version": binding["rights_version"], "expected_generation": 0}
    with TestClient(create_app(s2.settings, ui_dir=tmp_path / "no-ui")) as api:
        yield api, path, body


def work(s2):
    with s2.engine.connect() as conn:
        return tuple(conn.scalar(select(func.count()).select_from(table)) for table in (Job, QuotaLedgerEntry))


def history(s2):
    with s2.engine.connect() as conn:
        return conn.scalars(select(AuditLog.detail).where(AuditLog.action == "publication.prepare")
                            .order_by(AuditLog.id)).all()


def test_persisted_receipt_addresses_one_exact_master_and_destination(s2, approved, scenario):
    api, path, body = scenario
    item, version, master = approved
    before = work(s2), item_row(s2, item["id"])
    assert api.get(path).status_code == 404
    assert api.put(path, json=body).status_code == 403
    assert api.put(path, headers=UI, json={**body, "upload": True}).status_code == 422
    response = api.put(path, headers=UI, json=body)
    assert response.status_code == 200, response.text
    receipt = response.json()
    assert receipt == {
        "id": receipt["id"], "account_id": s2.account, "content_item_id": item["id"],
        "edit_version_id": version["id"], "artifact_id": master["id"], "sha256": master["sha256"],
        "decision_id": body["decision_id"], "state": "PREPARED", "rights_class": "OWN",
        "rights_version": body["rights_version"], "connection_id": path.split("/")[-1], "generation": 1}
    assert response.headers["cache-control"] == "no-store"
    assert api.put(path, headers=UI, json=body).json() == receipt
    with TestClient(create_app(s2.settings)) as fresh:
        assert fresh.get(path).json() == receipt
        assert fresh.get(path.replace("gaming", "food")).status_code == 404
    other = youtube_channels.save_channel(s2.engine, "food", A)
    wrong_account = path.replace(path.split("/")[-1], other["id"])
    assert api.put(wrong_account, headers=UI, json=body).status_code == 404
    assert api.put(wrong_account.replace("gaming", "food"), headers=UI, json=body).status_code == 404
    with pytest.raises(IntegrityError), write_transaction(s2.engine) as conn:
        conn.execute(update(Publication).where(Publication.id == receipt["id"]).values(connection_id=other["id"]))
    assert api.get(path).json() == receipt
    assert len(history(s2)) == 1
    assert (work(s2), item_row(s2, item["id"])) == before


def test_concurrent_preparations_share_one_identity_and_destinations_stay_distinct(s2, scenario):
    api, path, body = scenario
    gate = Barrier(2, timeout=30)

    def prepare(_):
        gate.wait()
        response = api.put(path, headers=UI, json=body)
        assert response.status_code == 200, response.text
        return response.json()

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(prepare, range(2))
    assert first == second
    assert len(history(s2)) == 1
    other = youtube_channels.save_channel(s2.engine, "gaming", B)
    path2 = path.replace(first["connection_id"], other["id"])
    assert api.put(path2, headers=UI, json=body).json()["detail"]["code"] == "CHANNEL_SELECTION_CHANGED"
    youtube_channels.select_channel(s2.engine, "gaming", other["id"])
    again = api.put(path2, headers=UI, json=body).json()
    assert again["id"] != first["id"] and again["sha256"] == first["sha256"]
    assert api.get(path).json() == first and len(history(s2)) == 2


def test_changed_rights_require_an_explicit_refresh_and_old_request_cannot_rebind(s2, scenario):
    api, path, body = scenario
    old = api.put(path, headers=UI, json=body).json()
    set_rights(s2, "LICENSED", "Synthetic permission", "Fixture")
    assert api.put(path, headers=UI, json=body).json()["detail"]["code"] == "READINESS_CHANGED"
    new = {**body, "rights_version": body["rights_version"] + 1}
    assert api.put(path, headers=UI, json=new).json()["detail"]["code"] == "PREPARATION_CHANGED"
    assert api.get(path).json() == old
    updated = api.put(path, headers=UI, json={**new, "expected_generation": old["generation"]}).json()
    assert updated["id"] == old["id"] and updated["generation"] == 2 and updated["rights_class"] == "LICENSED"
    assert api.put(path, headers=UI, json=body).status_code == 409
    assert [row["rights_version"] for row in history(s2)] == [1, 2]


@pytest.mark.parametrize(("change", "error"), [
    ("selection", "CHANNEL_SELECTION_CHANGED"), ("rights", "RIGHTS_UNKNOWN"),
    ("clear", "APPROVAL_REQUIRED"), ("version", "VERSION_SUPERSEDED"),
])
def test_race_after_real_hash_cannot_prepare(s2, approved, scenario, monkeypatch, change, error):
    api, path, body = scenario
    item, version, _ = approved
    other = youtube_channels.save_channel(s2.engine, "gaming", B)
    verify = artifacts.verify_complete

    def race(*args):
        assert verify(*args)
        monkeypatch.setattr(artifacts, "verify_complete", verify)
        if change == "selection":
            youtube_channels.select_channel(s2.engine, "gaming", other["id"])
        elif change == "rights":
            set_rights(s2, "UNKNOWN", None, None)
        elif change == "version":
            short_version(s2, item, words=6)
        else:
            service.review(s2.engine, s2.paths, s2.account, item["id"], decision="CLEARED",
                           expected_item_version=item_row(s2, item["id"])["version"], edit_version_id=version["id"])
        return True

    monkeypatch.setattr(artifacts, "verify_complete", race)
    response = api.put(path, headers=UI, json=body)
    assert response.status_code == 409 and response.json()["detail"]["code"] == error
    assert api.get(path).status_code == 404 and not history(s2)


def test_audit_failure_rolls_back_preparation(s2, scenario, monkeypatch):
    api, path, body = scenario
    original = audit.record

    def fail_after_audit(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("synthetic write interruption")

    with monkeypatch.context() as scoped:
        scoped.setattr(audit, "record", fail_after_audit)
        with pytest.raises(RuntimeError, match="synthetic write interruption"):
            api.put(path, headers=UI, json=body)
    assert api.get(path).status_code == 404 and not history(s2)
    assert api.put(path, headers=UI, json=body).json()["generation"] == 1
    assert len(history(s2)) == 1


def test_replay_checks_bytes_and_downgrade_preserves_existing_intent(s2, approved, scenario):
    api, path, body = scenario
    receipt = api.put(path, headers=UI, json=body).json()
    flip(file_of(s2, approved[2]))
    response = api.put(path, headers=UI, json=body)
    assert response.status_code == 409 and response.json()["detail"]["code"] == "RENDER_UNAVAILABLE"
    with pytest.raises(RuntimeError, match="prepared publications"):
        command.downgrade(alembic_config(s2.settings.db_url), "0009")
    assert current_revision(s2.settings.db_url) == "0010"
    assert api.get(path).json() == receipt and len(history(s2)) == 1
