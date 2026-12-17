"""Check the real localhost demo handshake with no identity or billing service."""
import hashlib
from concurrent.futures import ThreadPoolExecutor

import pytest
from tests.loopback_client import TestClient

from factory import desktop
from factory.backend.api.app import create_app
from factory.backend.api.routes.access_demo import COOKIE, ROOT

VERIFIER = "d" * 64
DIGEST = hashlib.sha256(VERIFIER.encode()).hexdigest()


@pytest.fixture
def client(tmp_path):
    settings = desktop.local_settings(tmp_path)
    settings.ensure_dirs()
    with TestClient(create_app(settings), headers={"X-Factory-Request": "1"}) as client:
        yield client


def issue(client):
    return client.post(ROOT + "/begin", json={"digest": DIGEST}).json()["code"]


def consume(client, code, verifier=VERIFIER):
    return client.post(ROOT + "/exchange", json={"code": code, "verifier": verifier})


def test_one_time_proof_and_local_guard(client):
    path = ROOT + "/begin"
    payload = {"digest": DIGEST}
    assert client.post(path, headers={"X-Factory-Request": "0"}, json=payload).status_code == 403
    assert client.post(path, headers={"Origin": "https://foreign.invalid"}, json=payload).status_code == 403
    assert client.post(path, json={**payload, "tier": "paid"}).status_code == 422
    code = issue(client)
    assert consume(client, code, "a" * 64).status_code == 401
    assert consume(client, code).status_code == 401
    code = issue(client)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: consume(client, code).status_code, range(2)))
    assert sorted(results) == [200, 401]


def test_demo_session_and_logout_do_not_grant_credit(client):
    path = ROOT + "/status"
    assert client.post(path).json()["state"] == "guest"
    result = consume(client, issue(client))
    cookie = result.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Path=" + ROOT in cookie
    assert COOKIE not in result.text
    for _ in range(2):
        response = client.post(path, json={"paid": True, "credits": 999})
        assert response.headers["cache-control"] == "no-store"
        info = response.json()
        assert info["sandbox"] and info["state"] == "active" and info["tier"] == "trial"
        assert info["expires_at"] and info["price"] is info["checkout"] is None
        assert info["credits"] == info["paid_limit"] == 0
    assert client.post(ROOT + "/logout").status_code == 200
    assert client.post(path).json()["state"] == "guest"
    assert not client.app.state.access_demo.sessions


def test_expiry_and_restart(client):
    state = client.app.state.access_demo
    code = issue(client)
    with state.lock:
        state.pending[hashlib.sha256(code.encode()).hexdigest()] = (0, DIGEST)
    assert consume(client, code).status_code == 401
    assert consume(client, issue(client)).status_code == 200
    with state.lock:
        state.sessions = dict.fromkeys(state.sessions, 0)
    assert client.post(ROOT + "/status").json()["state"] == "expired"
    assert consume(client, issue(client)).status_code == 200
    client.app.state.access_demo = type(state)()
    assert client.post(ROOT + "/status").json()["state"] == "expired"
