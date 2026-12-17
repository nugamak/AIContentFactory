"""Socpublic contract tests use only an in-process transport and secret store."""

import logging
from urllib.parse import parse_qs

import httpx
import pytest
from tests.loopback_client import TestClient
from sqlalchemy import func, select

from factory.backend.api.app import create_app
from factory.backend.core.ids import new_ulid
from factory.backend.database.base import make_session_factory
from factory.backend.database.models import Account, Job
from factory.backend.jobs import social_journal
from factory.backend.jobs.queue import X_UPLOAD_STAGE
from factory.backend.jobs.states import JobState
from factory.backend.services.config_service import seed_from_files
from factory.backend.services.socpublic import URL, VAULT_SERVICE
from factory.backend.services.youtube_verification import WindowsVault

ROOT = "/api/accounts/gaming/social/socpublic"
UI = {"X-Factory-Request": "1"}
FIXTURE_KEY = "local-socpublic-example-key"


@pytest.fixture
def setup(migrated, memory_keyring, monkeypatch):
    migrated.socpublic_enabled = True
    app = create_app(migrated)
    monkeypatch.setattr(WindowsVault, "backend", staticmethod(lambda: memory_keyring))
    with make_session_factory(app.state.engine).begin() as session:
        seed_from_files(session, migrated.configs_dir)
        accounts = dict(session.execute(select(Account.slug, Account.id)).all())

        def receipt(slug, post, stage=X_UPLOAD_STAGE):
            job_id = new_ulid()
            session.add(Job(
                id=job_id, account_id=accounts[slug], idempotency_key=job_id, stage=stage,
                resource_class="PUB", state=JobState.COMPLETED,
                payload={"account_id": accounts[slug], "sha256": "a" * 64, "edit_version_id": new_ulid(),
                         "artifact_id": new_ulid(), "user_id": "123"},
                result={"phase": "POST_CONFIRMED", "post_id": post},
            ))
            return job_id

        owned = receipt("gaming", "23501")
        foreign = receipt("food", "53210")
        simulated = receipt("gaming", "55555", social_journal.STAGE)
    with TestClient(app) as client:
        yield app, client, accounts, owned, foreign, simulated


def test_off_by_default(migrated):
    app = create_app(migrated)
    with TestClient(app) as client:
        assert client.get(ROOT).status_code == 404
        assert client.put(ROOT + "/credential", json={"key": FIXTURE_KEY}, headers=UI).status_code in {404, 405}
    assert ROOT.replace("gaming", "{slug}") not in app.openapi()["paths"]


def test_local_draft_persists_exact_publication_and_rejects_foreign_or_mock(setup, migrated):
    app, client, _, owned, foreign, simulated = setup
    app.state.socpublic_transport = httpx.MockTransport(lambda _: pytest.fail("unexpected provider request"))
    state = client.get(ROOT)
    assert state.headers["Cache-Control"] == "no-store"
    assert state.json()["connection"] == "NO_KEY"
    assert state.json()["launch_available"] is False
    post, = state.json()["posts"]
    assert (post["job_id"], post["url"], post["sha256"]) == (owned, "https://x.com/i/web/status/23501", "a" * 64)
    for rejected in (foreign, simulated):
        assert client.put(ROOT + "/draft", headers=UI, json={"job_id": rejected}).status_code == 404
    request = {"job_id": owned, "cap_rub": "200.00"}
    draft = client.put(ROOT + "/draft", headers=UI, json=request).json()
    assert draft == {"post": post, "cap_rub": "200.00", "total_cost_rub": None,
                     "spent_rub": None, "remaining_budget_rub": None, "state": "LOCAL_DRAFT"}
    assert client.put(ROOT + "/draft", headers=UI, json=request).json() == draft
    with TestClient(create_app(migrated)) as restarted:
        assert restarted.get(ROOT).json()["draft"] == draft
        assert restarted.get(ROOT.replace("gaming", "food")).json()["draft"] is None
    with app.state.engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(Job)) == 3
    for path in ("/add", "/cancel"):
        assert client.post(ROOT + path, headers=UI, json={}).status_code in {404, 405}


def test_only_explicit_read_uses_v2_and_returns_checked_fields(setup, memory_keyring, caplog, capfd):
    app, client, accounts, *_ = setup
    seen = []

    def handle(request):
        assert request.method == "POST" and str(request.url) == URL
        data = parse_qs(request.content.decode())
        assert data.pop("key") == [FIXTURE_KEY]
        action, = data.pop("action")
        seen.append((action, data))
        return httpx.Response(200, json={
            "services": [{"service": 100, "name": "Fixture", "category": "Test",
                          "rate": "1300.0000", "min": "1", "max": 1000, "private": FIXTURE_KEY}],
            "balance": {"balance": "145.2500", "currency": "RUB"},
            "status": {"status": "In progress", "remains": "64", "charge": "1.9500", "currency": "RUB"},
        }[action])

    app.state.socpublic_transport = httpx.MockTransport(handle)
    caplog.set_level(logging.INFO)
    assert client.post(ROOT + "/inspect", headers=UI, json={}).status_code == 409
    assert client.put(ROOT + "/credential", json={"key": FIXTURE_KEY}).status_code == 403
    for payload in ({"key": FIXTURE_KEY, "extra": FIXTURE_KEY}, {"key": [FIXTURE_KEY]}):
        bad = client.put(ROOT + "/credential", headers=UI, json=payload)
        assert bad.status_code == 422 and FIXTURE_KEY not in bad.text
    assert client.put(ROOT + "/credential", headers=UI, content="x" * 1025).status_code == 413
    stored = client.put(ROOT + "/credential", headers=UI, json={"key": FIXTURE_KEY})
    assert stored.json() == {"connection": "KEY_STORED"}
    assert memory_keyring.get_password(VAULT_SERVICE, accounts["gaming"]) == FIXTURE_KEY
    assert client.get(ROOT).json()["connection"] == "KEY_STORED"
    assert client.get(ROOT.replace("gaming", "food")).json()["connection"] == "NO_KEY"
    assert seen == []
    assert client.post(ROOT + "/inspect", headers=UI, json={"order_id": "foo23501"}).status_code == 422
    assert client.post(ROOT + "/inspect", headers=UI, json={"action": "add"}).status_code == 422
    result = client.post(ROOT + "/inspect", headers=UI, json={"order_id": "23501"})
    assert result.status_code == 200 and result.headers["Cache-Control"] == "no-store"
    assert seen == [("services", {}), ("balance", {}), ("status", {"order": ["23501"]})]
    assert result.json() == {
        "connection": "READ_VERIFIED", "balance_rub": "145.2500",
        "services": [{"id": "100", "name": "Fixture", "category": "Test", "min": 1, "max": 1000,
                      "rate_per_1000_rub": "1300.0000"}],
        "order": {"id": "23501", "state": "IN_PROGRESS", "remaining_executions": "64",
                  "per_execution_rub": "1.9500", "spent_rub": None, "remaining_budget_rub": None,
                  "post_binding_verified": False},
    }
    assert client.delete(ROOT + "/credential", headers=UI).json() == {"connection": "NO_KEY"}
    assert client.delete(ROOT + "/credential", headers=UI).json() == {"connection": "NO_KEY"}
    assert client.get(ROOT).json()["connection"] == "NO_KEY"
    assert FIXTURE_KEY not in result.text + caplog.text + "".join(capfd.readouterr())


@pytest.mark.parametrize(("scenario", "expected"), [
    ("timeout", "SOCPUBLIC_TIMEOUT"),
    ("redirect", "SOCPUBLIC_UNREACHABLE"),
    ("refused", "SOCPUBLIC_PROVIDER_REFUSED"),
    ("malformed", "SOCPUBLIC_REPLY_UNVERIFIED"),
    ("oversized", "SOCPUBLIC_REPLY_UNVERIFIED"),
    ("echo", "SOCPUBLIC_REPLY_UNVERIFIED"),
])
def test_provider_failure_has_no_retries_fallback_or_key_echo(setup, scenario, expected, caplog):
    app, client, *_ = setup
    seen = []

    def handle(request):
        seen.append(str(request.url))
        if scenario == "timeout":
            raise httpx.ReadTimeout(FIXTURE_KEY)
        if scenario == "redirect":
            return httpx.Response(307, headers={"Location": "https://elsewhere.invalid"})
        if scenario == "refused":
            return httpx.Response(200, json={"error": FIXTURE_KEY})
        if scenario == "oversized":
            return httpx.Response(200, content=b" " * (257 * 1024))
        if scenario == "echo":
            return httpx.Response(200, json=[{"service": 100, "name": FIXTURE_KEY, "category": "Test",
                                             "rate": "1", "min": 1, "max": 100}])
        return httpx.Response(200, json={"balance": "12.00", "currency": "USD"})

    app.state.socpublic_transport = httpx.MockTransport(handle)
    assert client.put(ROOT + "/credential", headers=UI, json={"key": FIXTURE_KEY}).status_code == 200
    response = client.post(ROOT + "/inspect", headers=UI, json={})
    assert response.json()["detail"]["code"] == expected
    assert seen == [URL]
    assert FIXTURE_KEY not in response.text + caplog.text
