"""Upload credentials are fresh, one-shot, privately held and bound to the one selected Google channel."""
import logging
import time
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from sqlalchemy import select

from factory.backend.database.models import Account, QuotaLedgerEntry
from factory.backend.discovery.config import youtube_config
from factory.backend.discovery.quota import used
from factory.backend.review.service import ReviewError
from factory.backend.services.publication_attempts import UPLOAD_SCOPE
from factory.backend.services.youtube_google import CHANNELS, CONSENT, SCOPE, TOKEN, VerificationError
from factory.backend.services.youtube_upload_credential import bind_upload_credential, upload_desktop_consent
from test_s3_youtube_verification import A, B, ROOT, UI, setup


class Exchange:
    def __init__(self, exchange=None, page=None):
        self.exchange = {"scope": UPLOAD_SCOPE + " " + SCOPE, "token_type": "Bearer", "expires_in": 3600,
                         "access_token": "ephemeral-upload-secret"} if exchange is None else exchange
        self.page = {"items": [{"kind": "youtube#channel", "id": A}]} if page is None else page
        self.before_return = None
        self.channel_response = None
        self.calls = []
        self.verifier = None

    def consent(self, client, verifier):
        assert client == "fixture-desktop"
        self.verifier = verifier
        return "test-upload-code", "http://127.0.0.1:49153/callback"

    def handle(self, req):
        self.calls.append(req.method)
        if str(req.url) == TOKEN:
            args = parse_qs(req.content.decode())
            assert req.method == "POST" and args["code_verifier"] == [self.verifier]
            assert args["code"] == ["test-upload-code"] and args["grant_type"] == ["authorization_code"]
            assert self.verifier not in str(req.url)
            return httpx.Response(200, json=self.exchange)
        assert str(req.url).split("?")[0] == CHANNELS and req.method == "GET"
        assert req.url.params["mine"] == "true" and req.headers["Authorization"] == "Bearer ephemeral-upload-secret"
        if self.before_return:
            self.before_return()
        if self.channel_response is not None:
            return self.channel_response
        return httpx.Response(200, json=self.page)


def bind(setup, exchange, *, account=None, configured=True, no_identity_allowance=False):
    api, url, vault, _, settings = setup
    engine = api.app.state.engine
    with engine.connect() as conn:
        aid = conn.scalar(select(Account.id).where(Account.slug == (account or "gaming")))
    cfg = youtube_config(settings.configs_dir)
    if configured:
        ops = {**cfg.operations, "resumable.status": cfg.operations["videos.list"], "resumable.chunk": cfg.operations["videos.list"]}
        if isinstance(configured, str):
            del ops[configured]
        cfg = cfg.model_copy(update={"operations": ops})
    if no_identity_allowance:
        bucket = cfg.operations["channels.list"].bucket
        empty = cfg.buckets[bucket].model_copy(update={"factory_allowance_per_day": 0})
        cfg = cfg.model_copy(update={"buckets": {**cfg.buckets, bucket: empty}})
    return bind_upload_credential(engine, aid, url.rsplit("/", 1)[1], client_id="fixture-desktop",
                                  client_secret="fixture-client-secret", consent=exchange.consent,
                                  transport=httpx.MockTransport(exchange.handle), quota_config=cfg, actor="cli")


def ledger(setup):
    with setup[0].app.state.engine.connect() as conn:
        return conn.execute(select(QuotaLedgerEntry.operation, QuotaLedgerEntry.outcome)).all()


def test_exact_same_bearer_proves_unique_selected_destination_and_double_scope(setup, caplog, capfd):
    caplog.set_level(logging.INFO)
    exchange = Exchange()
    bound = bind(setup, exchange)
    assert bound.grant.channel_id == A and bound.grant.connection_id == setup[1].rsplit("/", 1)[1]
    assert bound.grant.credential == "OAUTH" and bound.grant.scopes == {UPLOAD_SCOPE, SCOPE}
    assert bound.access_token == exchange.exchange["access_token"]
    bound.require_current()
    with pytest.raises(VerificationError, match="REAUTH_REQUIRED"):
        replace(bound, expires_at=time.monotonic()-1).require_current()
    assert exchange.calls == ["POST", "GET"] and ledger(setup) == [("channels.list", "OK")]
    assert setup[2].secrets == {}
    trace = caplog.text + capfd.readouterr().err + repr(bound)
    assert all(k not in trace for k in (exchange.verifier, bound.access_token, "test-upload-code", "fixture-client-secret"))


@pytest.mark.parametrize("scopes", [SCOPE, UPLOAD_SCOPE, "", SCOPE+" "+UPLOAD_SCOPE+" something", SCOPE+" "+SCOPE])
def test_provider_grant_must_explicitly_prove_both_scopes(setup, scopes):
    exchange = Exchange()
    exchange.exchange["scope"] = scopes
    with pytest.raises(VerificationError, match="SCOPE_MISMATCH"):
        bind(setup, exchange)
    assert exchange.calls == ["POST"] and ledger(setup) == []


@pytest.mark.parametrize("page", [
    {"items": []}, {"items": [{"kind": "youtube#channel", "id": B}]},
    {"items": [{"kind": "youtube#channel", "id": A}, {"kind": "youtube#channel", "id": B}]},
    {"items": [{"kind": "youtube#channel", "id": A}], "nextPageToken": "maybe-other"},
    {"items": [{"kind": "youtube#channel", "id": A}], "pageInfo": {"totalResults": 2}},
])
def test_missing_ambiguous_or_incomplete_identity_never_yields_upload_authority(setup, page):
    exchange = Exchange(page=page)
    with pytest.raises(VerificationError, match="CHANNEL_IDENTITY_UNCONFIRMED"):
        bind(setup, exchange)
    assert exchange.calls == ["POST", "GET"] and ledger(setup) == [("channels.list", "ERROR")]


def test_changed_selection_while_google_answers_and_cross_account(setup):
    exchange = Exchange()
    with pytest.raises(ReviewError) as foreign:
        bind(setup, exchange, account="food")
    assert foreign.value.code == "CHANNEL_NOT_FOUND" and exchange.verifier is None and not exchange.calls
    api = setup[0]
    other = api.post(ROOT, headers=UI, json={"channel_id": B}).json()
    def switch():
        assert api.put(ROOT + "/" + other["id"] + "/selection", headers=UI).is_success
    exchange.before_return = switch
    with pytest.raises(ReviewError) as changed:
        bind(setup, exchange)
    assert changed.value.code == "CHANNEL_SELECTION_CHANGED"
    assert exchange.calls == ["POST", "GET"] and ledger(setup) == [("channels.list", "OK")]


@pytest.mark.parametrize("configured", [False, "resumable.status", "resumable.chunk", "channels.list", "videos.insert"])
def test_default_unpriced_operations_block_before_any_consent(setup, configured):
    exchange = Exchange()
    with pytest.raises(VerificationError, match="RECOVERY_QUOTA_UNCONFIGURED"):
        bind(setup, exchange, configured=configured)
    assert exchange.verifier is None and not exchange.calls and ledger(setup) == []


def test_explicit_upload_consent_requests_online_pkce_both_scopes_without_browser_or_remote():
    seen = []
    def inspect(url):
        seen.append(url)
        query = parse_qs(urlsplit(url).query)
        assert url.split("?")[0] == CONSENT
        assert set(query["scope"][0].split()) == {UPLOAD_SCOPE, SCOPE}
        assert query["access_type"] == ["online"] and query["code_challenge_method"] == ["S256"]
        assert query["state"][0] and query["code_challenge"][0]
        return False
    with pytest.raises(VerificationError, match="BROWSER_UNAVAILABLE"):
        upload_desktop_consent("fixture", "a"*64, opener=inspect)
    assert len(seen) == 1


def test_known_exhausted_identity_allowance_avoids_opening_consent(setup):
    exchange = Exchange()
    with pytest.raises(VerificationError, match="CHANNEL_QUOTA_EXHAUSTED"):
        bind(setup, exchange, no_identity_allowance=True)
    assert exchange.verifier is None and exchange.calls == [] and ledger(setup) == []


@pytest.mark.parametrize(("failure", "outcome", "status", "charged"), [
    ("connect", "NOT_SENT", None, 0),
    ("read", "ERROR", 200, 1),
    ("connect_after_headers", "ERROR", 200, 1),
    ("close", "ERROR", 200, 1),
    ("malformed", "ERROR", 403, 1),
])
def test_identity_lookup_keeps_quota_and_http_status_after_headers(setup, failure, outcome, status, charged):
    exchange = Exchange()

    class BrokenBody(httpx.SyncByteStream):
        def __iter__(self):
            if failure == "read":
                raise httpx.ReadError("fixture body unavailable")
            if failure == "connect_after_headers":
                raise httpx.ConnectError("fixture body unavailable")
            yield b"{}"

        def close(self):
            if failure == "close":
                raise httpx.ConnectError("fixture close failed")

    def cannot_connect():
        raise httpx.ConnectError("fixture connection unavailable")

    if failure == "connect":
        exchange.before_return = cannot_connect
    elif failure == "malformed":
        exchange.channel_response = httpx.Response(403, content=b"invalid json")
    else:
        exchange.channel_response = httpx.Response(200, stream=BrokenBody())

    with pytest.raises(VerificationError, match="GOOGLE_UNAVAILABLE"):
        bind(setup, exchange)
    assert exchange.calls == ["POST", "GET"]
    with setup[0].app.state.engine.connect() as conn:
        entry = conn.execute(select(QuotaLedgerEntry.__table__)).one()
        assert (entry.operation, entry.outcome, entry.http_status) == ("channels.list", outcome, status)
        assert used(conn, entry.bucket, entry.quota_day) == charged
