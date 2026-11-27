"""PD-YOUTUBE: exercise a bound resumable session and the uploads marker without egress."""
from dataclasses import replace

import pytest

from factory.backend.core.ids import sha256_hex
from factory.backend.services.youtube_reconciliation import (
    Attempt, PlaylistPage, SessionReply, reconcile_unknown,
)

CHANNEL = "UC" + "a" * 22
OTHER = "UC" + "b" * 22
VIDEO = "AbC_def-123"
MARKER = "aicf:f7ae63d4c7814c1b9a2aba6f900d9778"
ATTEMPT = Attempt(account_id="account-a", connection_id="connection-a", publication_id="publication-a",
                  generation=2, channel_id=CHANNEL, byte_size=512, uploads_playlist="UUfixture", marker=MARKER,
                  description_sha256=sha256_hex("Fixture\n" + MARKER))


def video(channel=CHANNEL):
    return {"kind": "youtube#video", "id": VIDEO, "snippet": {"channelId": channel},
            "status": {"uploadStatus": "uploaded", "privacyStatus": "private"}}


def listed(vid=VIDEO, marker=MARKER, owner=CHANNEL):
    return {"snippet": {"description": "Fixture\n" + marker, "playlistId": ATTEMPT.uploads_playlist,
                        "videoOwnerChannelId": owner, "resourceId": {"kind": "youtube#video", "videoId": vid}},
            "contentDetails": {"videoId": vid}}


class Recorded:
    def __init__(self, session, *pages):
        self.session = session
        self.pages = list(pages)
        self.probes = []
        self.reads = []

    def session_status(self, attempt):
        self.probes.append(attempt)
        return self.session

    def uploads_page(self, attempt, token):
        self.reads.append((attempt, token))
        return self.pages.pop(0)


@pytest.mark.parametrize(("reply", "expected", "offset"), [
    (SessionReply(201, video()), "REMOTE_VIDEO_FOUND", None),
    (SessionReply(200, video()), "REMOTE_VIDEO_FOUND", None),
    (SessionReply(308, received_range="bytes=0-255"), "SESSION_INCOMPLETE", 256),
    (SessionReply(308), "SESSION_INCOMPLETE", 0),
    (SessionReply(308, received_range="bytes=4-20"), "UNKNOWN", None),
    (SessionReply(308, received_range="bytes=0-512"), "UNKNOWN", None),
    (SessionReply(308, received_range="bytes=0-511"), "UNKNOWN", None),
    (SessionReply(308, received_range="bytes=0-" + "9" * 5000), "UNKNOWN", None),
    (SessionReply(201, video(OTHER)), "UNKNOWN", None),
    (SessionReply(201, {**video(), "status":{"uploadStatus":"rejected"}}), "UNKNOWN", None),
    (SessionReply(503), "UNKNOWN", None), (SessionReply(401), "UNKNOWN", None),
])
def test_session_evidence_has_priority_and_cannot_approve_republication(reply, expected, offset):
    provider = Recorded(reply)
    evidence = reconcile_unknown(ATTEMPT, provider, page_budget=1)
    assert evidence.state == expected and evidence.received_bytes == offset
    assert evidence.video_id == (VIDEO if expected == "REMOTE_VIDEO_FOUND" else None)
    assert provider.probes == [ATTEMPT] and provider.reads == []


def test_exact_marker_on_bound_channels_uploads_after_expired_session():
    provider = Recorded(SessionReply(404), PlaylistPage([listed(marker=MARKER+"x")], "page2"),
                        PlaylistPage([listed()]))
    evidence = reconcile_unknown(ATTEMPT, provider, page_budget=2)
    assert (evidence.state, evidence.video_id) == ("REMOTE_VIDEO_FOUND", VIDEO)
    assert provider.reads == [(ATTEMPT,None),(ATTEMPT,"page2")]


@pytest.mark.parametrize("pages", [
    [PlaylistPage([])],
    [PlaylistPage([listed()], "later")],
    [PlaylistPage([listed(), listed("12345678901")])],
    [PlaylistPage([listed(owner=OTHER)])],
    [PlaylistPage([listed(marker="prefix"+MARKER)])],
    [PlaylistPage([{"snippet":{"description":MARKER}}])],
    [PlaylistPage([{**listed(), "contentDetails":{"videoId":"12345678901"}}])],
])
def test_missing_ambiguous_partial_or_foreign_marker_remains_unknown(pages):
    provider = Recorded(SessionReply(404), *pages)
    assert reconcile_unknown(ATTEMPT, provider, page_budget=1).state == "UNKNOWN"
    assert len(provider.reads) == 1


def test_no_unbounded_read_or_fallback_and_no_invented_marker():
    loop = Recorded(SessionReply(404), PlaylistPage([], "same"), PlaylistPage([], "same"))
    assert reconcile_unknown(ATTEMPT, loop, page_budget=5).state == "UNKNOWN"
    assert len(loop.reads) == 2
    for attempt, budget in ((replace(ATTEMPT, marker=None), 2), (replace(ATTEMPT, marker="Video"), 2), (ATTEMPT, 0)):
        provider = Recorded(None)
        assert reconcile_unknown(attempt, provider, page_budget=budget).state == "UNKNOWN"
        assert provider.reads == []


def test_absent_session_can_match_recorded_marker():
    provider = Recorded(None, PlaylistPage([listed()]))
    evidence = reconcile_unknown(ATTEMPT, provider, page_budget=1)
    assert evidence.video_id == VIDEO and provider.probes == [ATTEMPT]


@pytest.mark.parametrize("digest", [None, "", "invalid"])
def test_marker_without_a_bound_description_never_starts_playlist_recovery(digest):
    provider = Recorded(SessionReply(404), PlaylistPage([listed()]))
    evidence = reconcile_unknown(replace(ATTEMPT, description_sha256=digest), provider, page_budget=1)
    assert (evidence.state, evidence.reason, evidence.video_id) == ("UNKNOWN", "NO_MARKER_BINDING", None)
    assert provider.reads == []
