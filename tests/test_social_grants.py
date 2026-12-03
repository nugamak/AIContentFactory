"""Cross-account and revision fencing with a local double of WindowsVault. No OAuth or keyring I/O."""
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from factory.backend.database.base import make_engine
from factory.backend.review.service import ReviewError
from factory.backend.services import social_grants as grants, social_hub as hub
from factory.backend.services.social_providers import CATALOG
from factory.backend.services.social_tables import links
from factory.backend.services.youtube_google import VerificationError


class LocalVault:
    def __init__(self):
        self.secrets = {}

    def read(self, name, user):
        return self.secrets.get((name, user))

    def write(self, name, user, value):
        if value is None:
            del self.secrets[name, user]
        else:
            self.secrets[name, user] = value


@pytest.fixture
def db(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'grants.sqlite'}")
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE accounts (id VARCHAR(26) PRIMARY KEY)")
        conn.exec_driver_sql("INSERT INTO accounts VALUES ('tenant-a'), ('tenant-b')")
        links.create(conn)
    try:
        yield engine
    finally:
        engine.dispose()


NOW = datetime(2026, 11, 27, tzinfo=UTC)


def setup_link(db, platform="X", tenant="tenant-a"):
    spec = CATALOG[platform]
    body = {"platform": platform, "external_id": spec["external_id_example"], "label": "fixture",
            "scopes": spec["required_scopes"]}
    row = hub.link(db, tenant, body)
    binding = grants.Binding(tenant, row["id"], platform, body["external_id"], row["version"])
    return binding, body


def record(db, bound, vault, **overrides):
    options = dict(verified_subject=bound.external, scopes=CATALOG[bound.platform]["required_scopes"],
                   expires_at=NOW + timedelta(minutes=5), credential="fixture-only-credential", vault=vault)
    grants.record_fixture_grant(db, bound, **(options | overrides))


def diagnose(db, bound, vault, now=NOW):
    return grants.cached_diagnosis(db, bound.account, bound.connection, expected_version=bound.revision, vault=vault, now=now)


@pytest.mark.parametrize("platform", CATALOG)
def test_grant_diagnosis_binds_separate_tenant_subject_revision_scopes_and_expiry(db, platform):
    bound, body = setup_link(db, platform)
    other, _ = setup_link(db, platform, "tenant-b")
    vault = LocalVault()
    assert diagnose(db, bound, vault)["state"] == "CREDENTIAL_MISSING"
    with pytest.raises(VerificationError, match="GRANT_BINDING_MISMATCH"):
        record(db, bound, vault, verified_subject="different-external")
    with pytest.raises(ReviewError):
        record(db, replace(bound, account=other.account), vault)
    assert not vault.secrets
    record(db, bound, vault)
    record(db, bound, vault)
    state = diagnose(db, bound, vault)
    assert state == dict(state="CACHED_UNVERIFIED", revision=1, missing_scopes=[], live_verified=False)
    assert "credential" not in json.dumps(state)
    assert diagnose(db, other, vault)["state"] == "CREDENTIAL_MISSING"
    assert diagnose(db, bound, vault, NOW + timedelta(minutes=5))["state"] == "EXPIRED"
    with pytest.raises(VerificationError, match="GRANT_REVISION_CONFLICT"):
        record(db, bound, vault, credential="other-fixture")
    with db.connect() as conn:
        assert "fixture-only-credential" not in str(conn.execute(links.select()).all())
    record(db, other, vault, scopes=body["scopes"][:-1])
    assert diagnose(db, other, vault)["missing_scopes"] == body["scopes"][-1:]
    assert diagnose(db, other, vault)["state"] == "MISSING_SCOPES"


def test_fenced_rotation_then_revoke_purges_only_retired_revision(db):
    bound, body = setup_link(db)
    vault = LocalVault()
    record(db, bound, vault)
    hub.revoke(db, bound.account, bound.connection, 1)
    hub.link(db, bound.account, {**body, "expected_version": 2})
    rotated = replace(bound, revision=3)
    assert diagnose(db, bound, vault)["state"] == "BINDING_CHANGED"
    assert diagnose(db, rotated, vault)["state"] == "CREDENTIAL_MISSING"
    with pytest.raises(VerificationError, match="GRANT_BINDING_MISMATCH"):
        record(db, bound, vault)
    with pytest.raises(VerificationError, match="GRANT_BINDING_MISMATCH"):
        grants.forget_retired_fixture_grant(db, rotated, vault=vault)
    record(db, rotated, vault, credential="new-fixture", previous_revision=1)
    assert vault.read(bound.locator, "grant") is None
    assert diagnose(db, rotated, vault)["state"] == "CACHED_UNVERIFIED"
    hub.revoke(db, rotated.account, rotated.connection, 3)
    assert diagnose(db, replace(bound, revision=4), vault)["state"] == "REVOKED"
    grants.forget_retired_fixture_grant(db, rotated, vault=vault)
    grants.forget_retired_fixture_grant(db, rotated, vault=vault)
    assert not vault.secrets


def test_different_subject_malformed_record_and_unavailable_vault_fail_closed(db, monkeypatch):
    bound, _ = setup_link(db)
    vault = LocalVault()
    record(db, bound, vault)
    encoded = json.loads(vault.read(bound.locator, "grant"))
    encoded["binding"]["external"] = "different"
    vault.write(bound.locator, "grant", json.dumps(encoded))
    assert diagnose(db, bound, vault)["state"] == "INVALID_RECORD"
    vault.write(bound.locator, "grant", "{")
    assert diagnose(db, bound, vault)["state"] == "INVALID_RECORD"
    def unavailable(*_):
        raise VerificationError("STORE_UNAVAILABLE")
    monkeypatch.setattr(vault, "read", unavailable)
    assert diagnose(db, bound, vault)["state"] == "STORE_UNAVAILABLE"


def test_revision_change_during_vault_read_never_reports_old_proof(db, monkeypatch):
    bound, _ = setup_link(db)
    vault = LocalVault()
    record(db, bound, vault)
    original = vault.read
    def changing(name, user):
        hub.revoke(db, bound.account, bound.connection, 1)
        return original(name, user)
    monkeypatch.setattr(vault, "read", changing)
    assert diagnose(db, bound, vault) == dict(state="BINDING_CHANGED", revision=2, missing_scopes=[], live_verified=False)


def test_refresh_rotation_replay_and_stale_refresh_cannot_overwrite_winner(db):
    bound, _ = setup_link(db)
    vault = LocalVault()
    record(db, bound, vault)
    def rotate(old, new):
        grants.rotate_fixture_credential(db, bound, previous=old, renewed=new,
                                         expires_at=NOW + timedelta(minutes=30), vault=vault)
    rotate("fixture-only-credential", "renewed-1")
    rotate("fixture-only-credential", "renewed-1")
    with pytest.raises(VerificationError, match="GRANT_REVISION_CONFLICT"):
        rotate("fixture-only-credential", "racing-refresh")
    assert json.loads(vault.read(bound.locator, "grant"))["credential"] == "renewed-1"
    assert diagnose(db, bound, vault, NOW + timedelta(minutes=10))["state"] == "CACHED_UNVERIFIED"
    hub.revoke(db, bound.account, bound.connection, 1)
    with pytest.raises(VerificationError, match="GRANT_BINDING_MISMATCH"):
        rotate("renewed-1", "late-refresh")
