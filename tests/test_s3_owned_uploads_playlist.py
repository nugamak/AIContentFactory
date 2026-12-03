"""Recovery obtains its uploads playlist from the original channel's read-only credential."""
from contextlib import contextmanager
from dataclasses import replace

import httpx
import pytest
from sqlalchemy import select

from factory.backend.database.models import Account, QuotaLedgerEntry
from factory.backend.services import youtube_channels
from factory.backend.services.youtube_google import CHANNELS, OWNED_PLAYLIST_IDENTITY_PAGES, SCOPE, TOKEN, VIDEOS, GoogleReadOnly
from factory.backend.services.youtube_verification import ChannelVerification
from test_s3_youtube_reconciliation import ATTEMPT, MARKER, VIDEO, listed, video
from test_s3_youtube_verification import A, B, setup

PLAYLIST = "PL_expected_uploads"
PLAYLIST_ITEMS = "https://www.googleapis.com/youtube/v3/playlistItems"


def owned(channel=A, playlist=PLAYLIST):
    return {"kind": "youtube#channel", "id": channel, "contentDetails": {"relatedPlaylists": {"uploads": playlist}}}


class ReadOnlyGoogle:
    def __init__(self):
        self.pages = [{"items": [owned()]}]
        self.calls = []
        self.scope = SCOPE
        self.before = {}
        self.refuse_quota = False

    def handle(self, request):
        url = str(request.url.copy_with(query=None))
        self.calls.append(url)
        if url in self.before:
            self.before[url]()
        if url == TOKEN:
            assert request.method == "POST" and b"grant_type=refresh_token" in request.content
            return httpx.Response(200, json={"access_token": "fixture-read", "scope": self.scope, "token_type": "bearer"})
        assert request.method == "GET" and not request.content
        assert request.headers["Authorization"] == "Bearer fixture-read"
        if url == CHANNELS:
            assert request.url.params["part"] == "id,contentDetails" and request.url.params["mine"] == "true"
            if self.refuse_quota:
                return httpx.Response(403, json={"error": {"errors": [{"reason": "quotaExceeded"}]}})
            return httpx.Response(200, json=self.pages.pop(0))
        if url == PLAYLIST_ITEMS:
            assert request.url.params["playlistId"] == PLAYLIST
            item = listed()
            item["snippet"]["playlistId"] = PLAYLIST
            return httpx.Response(200, json={"items": [item]})
        assert url == VIDEOS and request.url.params["id"] == VIDEO
        item = video()
        item["snippet"]["description"] = "Fixture\n" + MARKER
        return httpx.Response(200, json={"items": [item]})

    @contextmanager
    def provider(self, client_id, secret):
        transport = httpx.MockTransport(self.handle)
        with httpx.Client(transport=transport, trust_env=False) as http:
            yield GoogleReadOnly(client_id, secret, http, lambda *_: pytest.fail("Unexpected consent"),
                                 video_transport=transport)


@pytest.fixture
def bound(setup):
    api, url, vault, _, settings = setup
    engine = api.app.state.engine
    with engine.connect() as conn:
        account = conn.scalar(select(Account.id).where(Account.slug == "gaming"))
    provider = ReadOnlyGoogle()
    checker = ChannelVerification(settings, engine, vault=vault, provider=provider.provider)
    attempt = replace(ATTEMPT, account_id=account, connection_id=url.rsplit("/", 1)[1],
                      uploads_playlist="PL_caller_supplied")
    vault.write(checker.locator(attempt.connection_id), "refresh", "fixture-refresh")
    return checker, attempt, provider


def ledger(checker):
    q = QuotaLedgerEntry
    with checker.engine.connect() as conn:
        return conn.execute(select(q.account_id, q.credential, q.operation, q.outcome, q.units).order_by(q.id)).all()


def test_owned_playlist_and_final_video_use_only_verified_read_authority(bound):
    checker, attempt, fake = bound
    fake.pages = [{"items": [owned(B, "PL_other")], "nextPageToken": "more"}, {"items": [owned()]}]
    result = checker.observe_marked_upload(attempt, page_budget=1)
    assert (result.state, result.reason, result.video_id) == ("REMOTE_VIDEO_FOUND", "UPLOADS_MARKER", VIDEO)
    assert fake.calls == [TOKEN, CHANNELS, CHANNELS, PLAYLIST_ITEMS, VIDEOS]
    assert ledger(checker) == [(attempt.account_id, "OAUTH", op, "OK", 1)
                               for op in ("channels.list", "channels.list", "playlistItems.list", "videos.list")]


@pytest.mark.parametrize("pages,reason", [
    ([{"items": [owned(B)]}], "CHANNEL_MISMATCH"),
    ([{"items": [{"kind": "youtube#channel", "id": A}]}], "UPLOADS_PLAYLIST_UNVERIFIED"),
    ([{"items": [owned(playlist="https://foreign/playlist")]}], "UPLOADS_PLAYLIST_UNVERIFIED"),
    ([{"items": [{"kind": "youtube#video", "id": A}]}], "INVALID_CHANNEL_EVIDENCE"),
    ([{"items": [owned()], "nextPageToken": "more"}, {"items": [owned(playlist="PL_other")]}], "INVALID_CHANNEL_EVIDENCE"),
    ([{"items": [owned()], "nextPageToken": "more"}, {"items": [], "nextPageToken": "more"}], "INVALID_CHANNEL_EVIDENCE"),
    ([{"items": [owned()], "nextPageToken": ""}], "INVALID_CHANNEL_EVIDENCE"),
    ([{"items": [owned()] if n == 0 else [], "nextPageToken": str(n)}
      for n in range(OWNED_PLAYLIST_IDENTITY_PAGES)], "CHANNEL_PAGE_BUDGET"),
])
def test_absent_malformed_or_incomplete_identity_does_not_reach_playlist(bound, pages, reason):
    checker, attempt, fake = bound
    fake.pages = list(pages)
    result = checker.observe_marked_upload(attempt, page_budget=1)
    assert (result.state, result.reason, result.video_id) == ("UNKNOWN", reason, None)
    assert fake.calls == [TOKEN] + [CHANNELS] * len(pages)
    assert checker.vault.read(checker.locator(attempt.connection_id), "refresh") == "fixture-refresh"


def test_no_consent_cross_account_or_read_without_original_marker(bound):
    checker, attempt, fake = bound
    for invalid, budget, reason in ((replace(attempt, marker=None), 1, "NO_MARKER_BINDING"),
                                    (replace(attempt, description_sha256=None), 1, "NO_MARKER_BINDING"),
                                    (attempt, 0, "PAGE_BUDGET"), (attempt, True, "PAGE_BUDGET"),
                                    (replace(attempt, account_id="another"), 1, "CHANNEL_SELECTION_CHANGED"),
                                    (replace(attempt, channel_id=B), 1, "CHANNEL_SELECTION_CHANGED")):
        result = checker.observe_marked_upload(invalid, page_budget=budget)
        assert (result.state, result.reason) == ("UNKNOWN", reason)
    checker.vault.write(checker.locator(attempt.connection_id), "refresh", None)
    assert checker.observe_marked_upload(attempt, page_budget=1).reason == "AUTH_REQUIRED"
    assert not fake.calls and not ledger(checker)


def test_scope_and_provider_quota_are_enforced_per_read(bound):
    checker, attempt, fake = bound
    fake.scope += " https://www.googleapis.com/auth/youtube.upload"
    assert checker.observe_marked_upload(attempt, page_budget=1).reason == "SCOPE_MISMATCH"
    assert fake.calls == [TOKEN] and not ledger(checker)
    fake.scope = SCOPE
    fake.refuse_quota = True
    for _ in range(2):
        assert checker.observe_marked_upload(attempt, page_budget=1).reason == "CHANNEL_QUOTA_EXHAUSTED"
    assert fake.calls == [TOKEN, TOKEN, CHANNELS]
    assert ledger(checker) == [(attempt.account_id, "OAUTH", "channels.list", "QUOTA_EXCEEDED", 1)]


@pytest.mark.parametrize("switch_at,reads", [(TOKEN, []), (CHANNELS, [CHANNELS]),
                                            (PLAYLIST_ITEMS, [CHANNELS, PLAYLIST_ITEMS]),
                                            (VIDEOS, [CHANNELS, PLAYLIST_ITEMS, VIDEOS])])
def test_original_channel_is_rechecked_between_observations(bound, switch_at, reads):
    checker, attempt, fake = bound
    other = youtube_channels.save_channel(checker.engine, "gaming", B)
    fake.before[switch_at] = lambda: youtube_channels.select_channel(checker.engine, "gaming", other["id"])
    result = checker.observe_marked_upload(attempt, page_budget=1)
    assert (result.state, result.reason, result.video_id) == ("UNKNOWN", "CHANNEL_SELECTION_CHANGED", None)
    assert fake.calls == [TOKEN, *reads]
