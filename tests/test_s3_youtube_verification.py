"""Exercise the real OAuth client and API with an in-process Google and isolated credentials."""

import base64
import hashlib
import logging
import socket
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from http.client import HTTPConnection
from threading import Event
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import pytest
from tests.loopback_client import TestClient
from sqlalchemy import select

from factory.backend.api.app import create_app
from factory.backend.database.base import make_session_factory
from factory.backend.database.models import Account, Publication, QuotaLedgerEntry
from factory.backend.services.config_service import seed_from_files
from factory.backend.services.youtube_google import CHANNELS, CONSENT, SCOPE, TOKEN, GoogleReadOnly, desktop_consent
from factory.backend.services.youtube_google import VerificationError
from factory.backend.services.youtube_verification import ChannelVerification, WindowsVault

UI = {"X-Factory-Request": "1"}
A, B = "UC" + "a" * 22, "UC" + "b" * 22
ROOT = "/api/accounts/gaming/youtube-channels"
OTHER = "/api/accounts/food/youtube-channels"


class TestVault:
    __test__ = False

    def __init__(self):
        self.secrets = {}
        self.fail_write = False
        self.fail_read = False

    def read(self, locator, user):
        if self.fail_read:
            raise VerificationError("STORE_UNAVAILABLE")
        return self.secrets.get((locator, user))

    def write(self, locator, user, value):
        if self.fail_write:
            raise VerificationError("STORE_UNAVAILABLE")
        if value is None:
            del self.secrets[locator, user]
        else:
            self.secrets[locator, user] = value


class FakeGoogle:
    def __init__(self):
        self.mode = "ok"
        self.calls = []
        self.entered, self.resume = Event(), Event()
        self.verifier = None

    def consent(self, client_id, verifier):
        assert client_id == "fixture-desktop"
        if self.mode == "cancel":
            raise VerificationError("CANCELLED")
        self.verifier = verifier
        return "test-secret-code", "http://127.0.0.1:54321/callback"

    def handle(self, request):
        url = str(request.url).split("?")[0]
        self.calls.append((request.method, url))
        if url == TOKEN and request.method == "POST":
            form = parse_qs(request.content.decode())
            if form["grant_type"] == ["refresh_token"]:
                assert form["refresh_token"] == ["test-secret-refresh"]
            else:
                assert form["code"] == ["test-secret-code"] and form["code_verifier"] == [self.verifier]
            if self.mode == "revoked":
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"scope": SCOPE if self.mode != "wide" else SCOPE + " extra",
                                             "access_token": "test-secret-access", "token_type": "Bearer",
                                             "refresh_token": "test-secret-refresh"})
        assert (request.method, url) == ("GET", CHANNELS)
        assert request.headers["Authorization"] == "Bearer test-secret-access"
        assert request.url.params["mine"] == "true" and request.url.params["part"] == "id"
        if self.mode == "pause":
            self.entered.set()
            assert self.resume.wait(timeout=8)
        if self.mode == "down":
            return httpx.Response(503)
        if self.mode == "quota" and "pageToken" in request.url.params:
            return httpx.Response(403, json={"error": {"errors": [{"reason": "quotaExceeded"}]}})
        if self.mode == "no_connection":
            raise httpx.ConnectError("synthetic connect failure")
        if self.mode == "read_timeout":
            raise httpx.ReadTimeout("synthetic read timeout")
        if self.mode in {"other", "empty"}:
            return httpx.Response(200, json={"items": [] if self.mode == "empty" else [{"id": B}]})
        if "pageToken" not in request.url.params:
            return httpx.Response(200, json={"items": [{"id": B}], "nextPageToken": "next"})
        return httpx.Response(200, json={"items": [{"id": A}]})

    @contextmanager
    def client(self, client_id, secret):
        with httpx.Client(transport=httpx.MockTransport(self.handle), trust_env=False) as http:
            yield GoogleReadOnly(client_id, secret, http, self.consent)


@pytest.fixture
def setup(migrated, monkeypatch):
    connect = socket.socket.connect

    def loopback_only(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            assert address[0] in ("127.0.0.1", "::1"), "unexpected external transport"
        return connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", loopback_only)
    migrated.youtube_oauth_client_id = "fixture-desktop"
    app = create_app(migrated)
    with make_session_factory(app.state.engine).begin() as session:
        seed_from_files(session, migrated.configs_dir)
    vault, google = TestVault(), FakeGoogle()
    app.state.youtube_verification = ChannelVerification(migrated, app.state.engine, vault=vault, provider=google.client)
    with TestClient(app) as api:
        row = api.post(ROOT, headers=UI, json={"channel_id": A}).json()
        url = ROOT + "/" + row["id"]
        yield api, url, vault, google, migrated


def test_verified_exact_identity_is_scoped_persistent_and_secret_free(setup, caplog):
    api, url, vault, google, settings = setup
    other = api.post(OTHER, headers=UI, json={"channel_id": A}).json()
    other_url = OTHER + "/" + other["id"]
    assert api.post(url + "/verification").status_code == 403
    assert api.post(OTHER + "/" + url.split("/")[-1] + "/verification", headers=UI).status_code == 404
    assert google.calls == []
    response = api.post(url + "/verification", headers=UI)
    assert response.status_code == 200 and response.json()["authorization"] == "IDENTITY_VERIFIED"
    assert google.calls == [("POST", TOKEN), ("GET", CHANNELS), ("GET", CHANNELS)]
    assert api.get(url).json()["authorization"] == "IDENTITY_VERIFIED"
    assert api.get(other_url).json()["authorization"] == "AUTH_REQUIRED"
    assert api.post(other_url + "/verification", headers=UI).status_code == 200
    assert len(vault.secrets) == 2
    # A new app can use the same secure store. Restart never contacts Google.
    fresh = create_app(settings)
    fresh.state.youtube_verification = ChannelVerification(settings, fresh.state.engine, vault=vault, provider=google.client)
    with TestClient(fresh) as restarted:
        assert restarted.get(ROOT).json()["channels"][0]["authorization"] == "IDENTITY_VERIFIED"
    google.mode = "down"
    assert api.post(url + "/verification", headers=UI).json()["detail"]["code"] == "GOOGLE_UNAVAILABLE"
    assert len(vault.secrets) == 2  # transient failure must not erase credentials
    google.mode = "revoked"
    assert api.post(url + "/verification", headers=UI).json()["detail"]["code"] == "REAUTH_REQUIRED"
    assert api.get(url).json()["authorization"] == "AUTH_REQUIRED"
    assert api.get(other_url).json()["authorization"] == "IDENTITY_VERIFIED"
    with api.app.state.engine.connect() as conn:
        assert conn.execute(select(Publication.id)).all() == []
    assert "test-secret-" not in response.text + caplog.text
    for file in settings.db_path.parent.glob(settings.db_path.name + "*"):
        assert b"test-secret-" not in file.read_bytes()


def test_each_channel_page_is_reserved_before_transport_and_charged_to_the_account(setup, monkeypatch):
    api, url, _, google, _ = setup
    engine = api.app.state.engine
    ledger = QuotaLedgerEntry.__table__
    observed = []
    handle = google.handle

    def observe(request):
        if str(request.url).split("?")[0] == CHANNELS:
            with engine.connect() as conn:
                observed.append(list(conn.scalars(select(ledger.c.outcome).order_by(ledger.c.created_at))))
        return handle(request)

    monkeypatch.setattr(google, "handle", observe)
    assert api.post(url + "/verification", headers=UI).is_success
    assert observed == [["RESERVED"], ["OK", "RESERVED"]]
    with engine.connect() as conn:
        account_id = conn.scalar(select(Account.id).where(Account.slug == "gaming"))
        rows = conn.execute(select(ledger.c.operation, ledger.c.account_id, ledger.c.credential, ledger.c.bucket,
                                   ledger.c.units, ledger.c.outcome, ledger.c.http_status)).all()
    assert rows == [("channels.list", account_id, "OAUTH", "DEFAULT", 1, "OK", 200)] * 2


def test_provider_quota_refusal_stops_further_page_requests_and_keeps_credential(setup):
    api, url, vault, google, _ = setup
    assert api.post(url + "/verification", headers=UI).is_success
    original = dict(vault.secrets)
    google.mode = "quota"
    for _ in range(2):
        response = api.post(url + "/verification", headers=UI)
        assert response.status_code == 429 and response.json()["detail"]["code"] == "CHANNEL_QUOTA_EXHAUSTED"
    assert google.calls.count(("GET", CHANNELS)) == 4
    assert google.calls.count(("POST", TOKEN)) == 2
    assert vault.secrets == original
    with api.app.state.engine.connect() as conn:
        rows = conn.execute(select(QuotaLedgerEntry.outcome, QuotaLedgerEntry.units)
                            .where(QuotaLedgerEntry.http_status == 403)).all()
    assert rows == [("QUOTA_EXCEEDED", 1)]


@pytest.mark.parametrize("mode,outcome,units", [("no_connection", "NOT_SENT", 0),
                                                ("read_timeout", "ERROR", 1), ("down", "ERROR", 1)])
def test_only_provably_unsent_channel_requests_release_the_quota(setup, mode, outcome, units):
    api, url, _, google, _ = setup
    google.mode = mode
    assert api.post(url + "/verification", headers=UI).json()["detail"]["code"] == "GOOGLE_UNAVAILABLE"
    with api.app.state.engine.connect() as conn:
        assert conn.execute(select(QuotaLedgerEntry.outcome, QuotaLedgerEntry.units)).all() == [(outcome, units)]


@pytest.mark.parametrize(("mode", "expected"), [
    ("cancel", "CANCELLED"), ("other", "CHANNEL_MISMATCH"), ("empty", "CHANNEL_MISMATCH"),
    ("down", "GOOGLE_UNAVAILABLE"), ("wide", "SCOPE_MISMATCH"), ("store", "STORE_UNAVAILABLE"),
])
def test_refused_verification_never_marks_or_reselects(setup, mode, expected):
    api, url, vault, google, _ = setup
    google.mode = mode
    vault.fail_write = mode == "store"
    before = api.get(ROOT).json()
    response = api.post(url + "/verification", headers=UI)
    assert response.status_code >= 400 and response.json() == {"detail": {"code": expected}}
    assert api.get(ROOT).json() == before and not vault.secrets
    if mode == "cancel":
        assert not google.calls


def test_unavailable_client_or_vault_has_no_external_side_effects(setup, memory_keyring):
    api, url, vault, google, _ = setup
    vault.fail_read = True
    assert api.get(url).json()["authorization"] == "STORE_UNAVAILABLE"
    assert api.post(url + "/verification", headers=UI).json()["detail"]["code"] == "STORE_UNAVAILABLE"
    api.app.state.youtube_verification.client_id = None
    assert api.post(url + "/verification", headers=UI).json()["detail"]["code"] == "CLIENT_NOT_CONFIGURED"
    assert not google.calls and not vault.secrets
    # Even a working generic backend must never become the production credential store.
    with pytest.raises(VerificationError, match="STORE_UNAVAILABLE"):
        WindowsVault().write("fixture-locator", "refresh", "test-secret-refresh")
    assert memory_keyring.get_password("fixture-locator", "refresh") is None


def test_parallel_refresh_and_changed_selection_are_fenced(setup):
    api, url, vault, google, _ = setup
    assert api.post(url + "/verification", headers=UI).is_success
    second = api.post(ROOT, headers=UI, json={"channel_id": B}).json()
    second_url = ROOT + "/" + second["id"]
    assert api.post(second_url + "/verification", headers=UI).json()["detail"]["code"] == "SELECTION_CHANGED"
    google.calls.clear()
    google.mode = "pause"
    with ThreadPoolExecutor(2) as pool:
        pending = pool.submit(api.post, url + "/verification", headers=UI)
        try:
            assert google.entered.wait(timeout=8)
            duplicate = api.post(url + "/verification", headers=UI)
            assert duplicate.json()["detail"]["code"] == "ALREADY_CHECKING"
            assert api.put(second_url + "/selection", headers=UI).is_success
        finally:
            google.resume.set()
        assert pending.result(timeout=8).json()["detail"]["code"] == "SELECTION_CHANGED"
    assert google.calls.count(("POST", TOKEN)) == 1
    assert api.get(second_url).json()["authorization"] == "AUTH_REQUIRED"


def test_real_loopback_one_use_state_pkce_and_deadline(caplog, capfd):
    caplog.set_level(logging.INFO)
    verifier = "a" * 64
    results = []

    def browser(url):
        parsed = urlsplit(url)
        q = parse_qs(parsed.query)
        assert url.startswith(CONSENT + "?") and q["scope"] == [SCOPE]
        expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        assert q["code_challenge"] == [expected] and q["code_challenge_method"] == ["S256"]
        redirect = urlsplit(q["redirect_uri"][0])
        assert redirect.scheme == "http" and redirect.hostname == "127.0.0.1"

        def simulate_browser():
            # The browser is outside Factory's logging boundary. Send real loopback
            # requests without adding a client-side access log to this process.
            for state in ["incorrect", q["state"][0]]:
                query = urlencode({"state": state, "code": "test-secret-code"})
                with closing(HTTPConnection("127.0.0.1", redirect.port, timeout=3)) as local:
                    local.request("GET", f"{redirect.path}?{query}")
                    with local.getresponse() as response:
                        response.read()
                        results.append(response.status)

        futures.append(pool.submit(simulate_browser))
        return True

    futures = []
    with ThreadPoolExecutor(1) as pool:
        code, redirect = desktop_consent("fixture", verifier, opener=browser, timeout=4)
        futures[0].result(timeout=5)
    assert code == "test-secret-code" and results == [400, 200]
    with closing(HTTPConnection("127.0.0.1", urlsplit(redirect).port, timeout=1)) as client:
        with pytest.raises((ConnectionRefusedError, TimeoutError)):
            client.connect()  # Windows can time out instead of refusing immediately.
    with pytest.raises(VerificationError, match="ATTEMPT_EXPIRED"):
        desktop_consent("fixture", verifier, opener=lambda _: True, timeout=0.05)
    stderr = capfd.readouterr().err
    for secret in (code, verifier):
        assert secret not in caplog.text
        assert secret not in stderr
