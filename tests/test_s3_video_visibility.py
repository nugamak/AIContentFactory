"""Only an explicit read of a previously acknowledged video can report a visibility observation."""
from contextlib import contextmanager
from datetime import datetime
import logging
import httpx
import pytest
from sqlalchemy import select, update

from factory.backend.database.models import Job, PublicationAttempt, QuotaLedgerEntry
from factory.backend.jobs.queue import JobQueue
from factory.backend.services import publication_attempts as attempts
from factory.backend.services import youtube_channels
from factory.backend.services.youtube_google import GoogleReadOnly, SCOPE, TOKEN, VIDEOS
from factory.backend.services.youtube_verification import ChannelVerification
from master_helpers import UI
from test_s3_confirmed_marker import confirm, draft
from test_s3_publication_attempts import A, B, approved, book_fixture, leased, media, prepare_env, prepared, s2, scenario
from test_s3_youtube_verification import TestVault

VIDEO = "v1234567890"


def resource(upload="processed", privacy="public", video_id=VIDEO, channel=A):
    return {"kind": "youtube#video", "id": video_id, "snippet": {"channelId": channel},
            "status": {"uploadStatus": upload, "privacyStatus": privacy}}


class FakeStatus:
    def __init__(self):
        self.calls = []
        self.reply = {"items": [resource()]}
        self.status = 200
        self.during_read = None
        self.before_get = None
        self.failure = None

    def handle(self, request):
        url = str(request.url.copy_with(query=None))
        self.calls.append((request.method, url))
        if url == TOKEN and request.method == "POST":
            assert b"grant_type=refresh_token" in request.content
            if self.before_get:
                self.before_get()
            return httpx.Response(200, json={"access_token": "fixture-access", "token_type": "bearer", "scope": SCOPE})
        assert url == VIDEOS and request.method == "GET"
        assert request.url.params["id"] == VIDEO and request.url.params["part"] == "snippet,status"
        assert set(request.url.params.keys()) == {"id", "part", "fields"}
        assert request.headers["Authorization"] == "Bearer fixture-access" and not request.content
        self.fields = request.url.params["fields"]
        if self.during_read:
            self.during_read()
        if self.failure:
            raise self.failure
        return httpx.Response(self.status, json=self.reply)

    @contextmanager
    def provider(self, client_id, client_secret):
        def unexpected_consent(*args):
            pytest.fail("A visibility check must never open consent")

        transport = httpx.MockTransport(self.handle)
        with httpx.Client(transport=transport, trust_env=False) as http:
            yield GoogleReadOnly(client_id, client_secret, http, unexpected_consent, video_transport=transport)


@pytest.fixture
def visibility(s2, scenario, prepared, request):
    api, _, _ = scenario
    receipt, grant = prepared
    s2.settings.youtube_oauth_client_id = "fixture-readonly"
    vault, fake = TestVault(), FakeStatus()
    checker = ChannelVerification(s2.settings, s2.engine, vault=vault, provider=fake.provider)
    api.app.state.youtube_verification = checker
    marked = getattr(request, "param", False)
    kwargs = {}
    if marked:
        package = confirm(scenario, draft(scenario, receipt).json()).json()
        kwargs["video"] = package["video"]
    lease = leased(JobQueue(s2.engine), receipt, grant, **kwargs)
    claim = attempts.claim_submission(s2.engine, s2.paths, lease.job_id, lease.token, grant,
                                      reserve_in=book_fixture(s2.account), require_confirmed_package=marked)
    locator = checker.locator(receipt["connection_id"])
    url = "/api/accounts/gaming/publications/" + receipt["id"] + "/visibility"

    def acknowledge():
        def settle(conn, ticket):
            conn.execute(update(QuotaLedgerEntry).where(QuotaLedgerEntry.id == ticket.id)
                         .values(outcome=ticket.outcome, http_status=ticket.http_status))
        attempts.record_accepted_response(s2.engine, s2.account, receipt["id"], claim.quota_id, http_status=201,
                                          video=resource("uploaded", "private"), settle_in=settle)

    return api, url, acknowledge, vault, locator, fake, claim


def rows(engine, operation):
    with engine.connect() as conn:
        return conn.execute(select(QuotaLedgerEntry.account_id, QuotaLedgerEntry.credential, QuotaLedgerEntry.outcome,
                                   QuotaLedgerEntry.units, QuotaLedgerEntry.http_status)
                            .where(QuotaLedgerEntry.operation == operation).order_by(QuotaLedgerEntry.id)).all()


def test_observations_book_one_read_each_and_leave_private_upload_receipt_intact(visibility, s2, caplog):
    api, path, acknowledge, vault, locator, provider, claim = visibility
    acknowledge()
    vault.write(locator, "refresh", "fixture-refresh")
    original = rows(s2.engine, "videos.insert")
    caplog.set_level(logging.INFO, logger="httpx")
    observations = [(status, privacy) for status in ("processed", "uploaded", "failed", "rejected", "deleted")
                    for privacy in ("private", "unlisted", "public")]
    for status, privacy in observations:
        provider.reply = {"items": [resource(status, privacy)]}
        response = api.post(path, headers=UI, json={"expected_video_id": VIDEO})
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        result = response.json()
        assert datetime.fromisoformat(result.pop("checked_at")).utcoffset().total_seconds() == 0
        assert result == {"video_id": VIDEO, "channel_id": A, "state": "OBSERVED",
                          "privacy": privacy, "upload_status": status}
    ambiguous = [
        {"items": []}, {"items": [resource(video_id="OtherVid000")]}, {"items": [resource(channel=B)]},
        {"items": [resource(), resource()]}, {"items": [resource()], "nextPageToken": "other"},
        {"items": [resource("unknown")]}, {"items": [resource(privacy="other")]}, {"items": [None]},
    ]
    for reply in ambiguous:
        provider.reply = reply
        result = api.post(path, headers=UI, json={"expected_video_id": VIDEO}).json()
        assert (result["state"], result["privacy"], result["upload_status"]) == ("UNKNOWN", None, None)
    expected = len(observations) + len(ambiguous)
    assert provider.calls == [("POST", TOKEN), ("GET", VIDEOS)] * expected
    assert rows(s2.engine, "videos.list") == [(s2.account, "OAUTH", "OK", 1, 200)] * expected
    assert rows(s2.engine, "videos.insert") == original
    with s2.engine.connect() as conn:
        stored = conn.execute(select(PublicationAttempt.state, PublicationAttempt.video_id, PublicationAttempt.quota_id)).one()
    assert tuple(stored) == ("UPLOAD_ACCEPTED", VIDEO, claim.quota_id)
    messages = [record.getMessage() for record in caplog.records if record.name == "httpx"]
    assert any(TOKEN in message for message in messages)  # the logger really was active
    for message in messages:
        assert VIDEO not in message and "fixture-refresh" not in message and "fixture-access" not in message


def test_nonmatching_receipt_or_account_and_missing_consent_make_no_provider_request(visibility, s2):
    api, path, acknowledge, _, _, provider, _ = visibility
    body = {"expected_video_id": VIDEO}
    assert api.post(path, json=body).status_code == 403
    assert api.post(path, headers=UI, json=body).json()["detail"]["code"] == "RECEIPT_CHANGED"
    acknowledge()
    assert api.post(path.replace("/gaming/", "/food/"), headers=UI, json=body).status_code == 404
    assert api.post(path, headers=UI, json={"expected_video_id": "OtherVid000"}).status_code == 409
    assert api.post(path, headers=UI, json={**body, "url": "https://fixture.invalid"}).status_code == 422
    assert api.post(path, headers=UI, json=body).json()["detail"]["code"] == "AUTH_REQUIRED"
    assert provider.calls == [] and rows(s2.engine, "videos.list") == []


@pytest.mark.parametrize("change_when", ["before_get", "during_read"])
def test_selection_change_fences_the_observation(visibility, s2, change_when):
    api, path, acknowledge, vault, locator, provider, _ = visibility
    acknowledge()
    vault.write(locator, "refresh", "fixture-refresh")
    second = youtube_channels.save_channel(s2.engine, "gaming", B)
    setattr(provider, change_when, lambda: youtube_channels.select_channel(s2.engine, "gaming", second["id"]))
    response = api.post(path, headers=UI, json={"expected_video_id": VIDEO})
    assert response.status_code == 409 and "privacy" not in response.json()
    expected_calls = [("POST", TOKEN)] if change_when == "before_get" else [("POST", TOKEN), ("GET", VIDEOS)]
    assert provider.calls == expected_calls
    assert len(rows(s2.engine, "videos.list")) == int(change_when == "during_read")


def test_connection_failure_read_timeout_and_exhausted_quota(visibility, s2):
    api, path, acknowledge, vault, locator, provider, _ = visibility
    acknowledge()
    vault.write(locator, "refresh", "fixture-refresh")

    def check():
        return api.post(path, headers=UI, json={"expected_video_id": VIDEO})

    provider.failure = httpx.ConnectError("fixture")
    assert check().status_code == 503
    provider.failure = httpx.ReadTimeout("fixture")
    assert check().status_code == 503
    provider.failure = None
    provider.status = 403
    provider.reply = {"error": {"errors": [{"reason": "quotaExceeded"}]}}
    assert check().status_code == 429
    assert check().status_code == 429
    assert provider.calls == [("POST", TOKEN), ("GET", VIDEOS)] * 3
    assert rows(s2.engine, "videos.list") == [
        (s2.account, "OAUTH", "NOT_SENT", 0, None),
        (s2.account, "OAUTH", "ERROR", 1, None),
        (s2.account, "OAUTH", "QUOTA_EXCEEDED", 1, 403),
    ]


def test_unusable_or_denied_response_never_confirms_visibility(visibility, s2):
    api, path, acknowledge, vault, locator, provider, _ = visibility
    acknowledge()
    vault.write(locator, "refresh", "fixture-refresh")
    outcomes = [(200, {"items": "invalid"}, 503), (200, {"items": [], "padding": "x" * 65536}, 503),
                (302, {}, 503), (403, {"error": {"errors": [{"reason": "forbidden"}]}}, 503), (401, {}, 409)]
    for status, body, expected in outcomes:
        provider.status, provider.reply = status, body
        response = api.post(path, headers=UI, json={"expected_video_id": VIDEO})
        assert response.status_code == expected and "privacy" not in response.json()
    assert provider.calls == [("POST", TOKEN), ("GET", VIDEOS)] * len(outcomes)
    assert rows(s2.engine, "videos.list") == [(s2.account, "OAUTH", "ERROR", 1, status) for status, _, _ in outcomes]
    assert vault.read(locator, "refresh") == "fixture-refresh"


@pytest.mark.parametrize("visibility", [True], indirect=True)
def test_private_match_requires_exact_package_channel_processed_and_no_public_schedule(visibility, s2, prepared):
    import json

    api, path, acknowledge, vault, locator, provider, claim = visibility
    receipt, _ = prepared
    acknowledge()
    vault.write(locator, "refresh", "fixture-refresh")
    snippet = json.loads(claim.metadata)["snippet"]
    body = {"expected_video_id": VIDEO}
    checks = [
        ({}, {}, "MATCHED"),
        ({"publishAt": "2027-01-01T00:00:00Z"}, {}, "SCHEDULED"),
        ({"publishAt": None}, {}, "SCHEDULED"),
        ({"privacyStatus": "unlisted"}, {}, "NOT_PRIVATE"),
        ({"privacyStatus": "public"}, {}, "NOT_PRIVATE"),
        ({"uploadStatus": "uploaded"}, {}, "UNCONFIRMED"),
        ({}, {"title": "different"}, "METADATA_CHANGED"),
        ({}, {"description": snippet["description"].split("aicf:")[0]}, "METADATA_CHANGED"),
        ({}, {"description": None}, "UNCONFIRMED"),
        ({}, {"channelId": B}, None),
    ]
    for status, change, expected in checks:
        video = resource(privacy="private")
        video["status"].update(status)
        video["snippet"].update({**snippet, **change})
        provider.reply = {"items": [video]}
        response = api.post(path, headers=UI, json=body)
        assert response.status_code == 200 and "aicf:" not in response.text
        assert "publishAt" in provider.fields and "title,description" in provider.fields
        result = response.json()
        assert result.get("private_check") == expected
        assert result["local_master"] == {k: receipt[k] for k in ("artifact_id", "sha256", "generation")}
        assert result["state"] == ("OBSERVED" if expected else "UNKNOWN")
    assert len(rows(s2.engine, "videos.list")) == len(checks)
    assert len(rows(s2.engine, "videos.insert")) == 1

    def change_job():
        with s2.engine.begin() as conn:
            job = conn.scalar(select(PublicationAttempt.job_id).where(PublicationAttempt.publication_id == receipt["id"]))
            payload = conn.scalar(select(Job.payload).where(Job.id == job))
            payload["video"]["snippet"]["title"] += "!"
            conn.execute(update(Job).where(Job.id == job).values(payload=payload))

    provider.during_read = change_job
    exact = resource(privacy="private")
    exact["snippet"].update(snippet)
    provider.reply = {"items": [exact]}
    before = len(provider.calls)
    for _ in range(2):
        response = api.post(path, headers=UI, json=body)
        assert response.status_code == 409 and response.json()["detail"]["code"] == "RECEIPT_CHANGED"
        assert "MATCHED" not in response.text
    assert len(provider.calls) == before + 2
