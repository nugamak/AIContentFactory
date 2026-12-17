"""Phase 5 Discovery: YouTube adapter, quota ledger, dedup, rights, ranking, runs, retention, API.

Everything runs against the local fixture dataset (tests/fixtures) or an
in-memory httpx transport: no YouTube quota and no money is ever spent.
"""

from __future__ import annotations

import json
import shutil
import threading
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from tests.loopback_client import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError

from factory.backend.ai import budget
from factory.backend.ai.mock import MockAIProvider
from factory.backend.ai.roles import set_role_model
from factory.backend.api.app import create_app
from factory.backend.core.ids import new_ulid
from factory.backend.database.base import make_engine, make_session_factory, write_transaction
from factory.backend.database.models import (
    AICall,
    AuditLog,
    DiscoveryEvent,
    DiscoveryProfile,
    DiscoveryRun,
    Job,
    QuotaLedgerEntry,
    Source,
    SourceMetricSnapshot,
    SourceScore,
)
from factory.backend.discovery import profiles, retention, runs, sources
from factory.backend.discovery import service as svc
from factory.backend.discovery.config import ranking_config, youtube_config
from factory.backend.discovery.provider import ProviderError, SearchQuery, VideoMetadata, VideoStats
from factory.backend.discovery.quota import (
    QuotaGuard,
    QuotaRefused,
    RunStopped,
    bucket_status,
    quota_day,
    search_calls_left,
)
from factory.backend.discovery.ranking import Component, Previous, channel_outlier, order_score, velocity
from factory.backend.discovery.youtube import (
    FixtureTransport,
    HttpTransport,
    YouTubeProvider,
    classify_error,
    normalize_youtube_id,
    parse_channel,
    parse_count,
    parse_duration_us,
    parse_video,
    thumbnail,
)
from factory.backend.services.config_service import seed_from_files
from factory.backend.settings import PROJECT_ROOT
from tests.helpers import hold_run_job

FIXTURE = PROJECT_ROOT / "tests" / "fixtures" / "youtube_discovery.json"
NOW = datetime(2026, 10, 6, 12, 0, tzinfo=UTC)
UI = {"X-Factory-Request": "1"}


@pytest.fixture
def disc(migrated):
    settings = migrated.model_copy(update={"youtube_fixture_file": FIXTURE, "ai_mock_enabled": True})
    engine = make_engine(settings.db_url)
    factory = make_session_factory(engine)
    with factory.begin() as session:
        seed_from_files(session, settings.configs_dir)
    with factory() as session:
        gaming, food = svc.account_context(session, "gaming"), svc.account_context(session, "food")
    yield settings, engine, gaming, food
    engine.dispose()


def cfg(settings):
    return youtube_config(settings.configs_dir)


def make_profile(settings, engine, ctx, **params):
    base = {"queries": ["gaming"], "daily_search_allocation": 10}
    return profiles.create_profile(engine, cfg(settings), account_id=ctx.id, name=params.pop("name", "Main"),
                                   params={**base, **params}, actor="ui")


def executor_for(engine, settings, run_id, **kwargs):
    """An Executor holding the run's job lease, as the worker does (the run fence needs a real held lease)."""
    return runs.Executor(engine, settings, lease_token=hold_run_job(engine, run_id), **kwargs)


def run_now(settings, engine, ctx, profile_id, **executor):
    run = svc.start_run(engine, settings, ctx, profile_id, actor="ui")
    result = executor_for(engine, settings, run["id"], **executor).execute(run["id"])
    return run["id"], result


def count(engine, table, *where):
    with engine.connect() as conn:
        return conn.execute(select(func.count()).select_from(table.__table__).where(*where)).scalar_one()


def rows(engine, table, *where):
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(select(table.__table__).where(*where)).mappings()]


# -- YouTube adapter: normalisation of untrusted API data ------------------------------------


def test_video_ids_are_normalised_from_every_known_url_form():
    vid = "dQw4w9WgXcQ"
    for value in (vid, f"https://www.youtube.com/watch?v={vid}&t=10s", f"youtube.com/watch?feature=x&v={vid}",
                  f"https://youtu.be/{vid}?si=abc", f"https://m.youtube.com/shorts/{vid}",
                  f"https://www.youtube.com/embed/{vid}", f"https://www.youtube-nocookie.com/embed/{vid}",
                  f"https://music.youtube.com/watch?v={vid}", f"https://www.youtube.com/live/{vid}"):
        assert normalize_youtube_id(value) == vid, value
    for bad in ("", "short", "https://evil.example/watch?v=dQw4w9WgXcQ", "https://www.youtube.com/watch?v=bad",
                "javascript:alert(1)", f"https://www.youtube.com/channel/{vid}"):
        assert normalize_youtube_id(bad) is None, bad


@pytest.mark.parametrize("url", [
    "https://i.ytimg.com\\@evil.example/vi/fxVideo0001/mqdefault.jpg",
    "https://user@i.ytimg.com/vi/fxVideo0001/mqdefault.jpg",
    "https://i.ytimg.com.evil.example/vi/fxVideo0001/mqdefault.jpg",
    "http://i.ytimg.com/vi/fxVideo0001/mqdefault.jpg",
    "https://i.ytimg.com/vi/fxVideo0002/mqdefault.jpg",              # another video's picture
    "https://i.ytimg.com/vi/fxVideo0001/mq default.jpg",
    "javascript:alert(1)",
])
def test_only_the_videos_own_official_thumbnail_is_kept(url):
    assert thumbnail({"thumbnails": {"medium": {"url": url}}}, "fxVideo0001") is None
    good = "https://i.ytimg.com/vi/fxVideo0001/mqdefault.jpg"
    assert thumbnail({"thumbnails": {"medium": {"url": url}, "high": {"url": good}}}, "fxVideo0001") == good


def test_video_metadata_parsing_keeps_unknown_apart_from_zero():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    hidden_likes = parse_video(data["videos"]["fxVideo0004"])
    assert hidden_likes.likes is None and hidden_likes.views == 5200          # hidden = not reported, never 0
    assert hidden_likes.title.startswith("<img")                              # kept as plain text, rendered as text
    upcoming = parse_video(data["videos"]["fxVideo0006"])
    assert upcoming.views == 0 and upcoming.live_broadcast_content == "upcoming"   # a reported 0 stays 0
    assert parse_count("12") == 12 and parse_count(None) is None and parse_count("-1") is None
    assert parse_count(True) is None and parse_count("1e9") is None
    assert parse_duration_us("PT1H2M3S") == 3_723_000_000 and parse_duration_us("P1DT1S") == 86_401_000_000
    assert parse_duration_us("P0D") == 0 and parse_duration_us("1:00") is None
    channel = parse_channel(data["channels"]["UCfixtureChannel00000003"])
    assert channel.subscribers is None and channel.videos == 60               # hidden subscriber count
    item = dict(data["videos"]["fxVideo0001"])
    item["snippet"] = {**item["snippet"], "thumbnails": {"medium": {"url": "http://i.ytimg.com/x.jpg"},
                                                         "high": {"url": "https://evil.example/x.jpg"}},
                       "title": "a\x00b\u0007c", "channelId": "not-a-channel"}
    parsed = parse_video(item)
    assert parsed.thumbnail_url is None and parsed.title == "abc" and parsed.channel_id is None
    assert parse_video({"id": "../../etc/pwd"}) is None


def test_the_api_key_travels_in_a_header_never_in_the_url(monkeypatch):
    monkeypatch.setenv("YOUTUBE_API_KEY", "AIza-DO-NOT-LEAK")
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"items": []})

    transport = HttpTransport("https://www.googleapis.com/youtube/v3", "YOUTUBE_API_KEY",
                              transport=httpx.MockTransport(handler))
    transport.get("search", {"q": "x", "part": "id"})
    assert seen[0].headers["x-goog-api-key"] == "AIza-DO-NOT-LEAK"
    assert "DO-NOT-LEAK" not in str(seen[0].url) and "key=" not in str(seen[0].url)


@pytest.mark.parametrize("status, reason, code, transient", [
    (403, "quotaExceeded", "PROVIDER_QUOTA_EXHAUSTED", False),
    (403, "rateLimitExceeded", "RATE_LIMITED", True),
    (429, None, "RATE_LIMITED", True),
    (400, "keyInvalid", "INVALID_CREDENTIAL", False),
    (403, "forbidden", "FORBIDDEN", False),
    (503, "backendError", "UNAVAILABLE", True),
    (400, "invalidParameter", "BAD_REQUEST", False),
])
def test_provider_errors_become_factory_codes_and_wording(status, reason, code, transient):
    err = classify_error(status, reason)
    assert (err.code, err.transient) == (code, transient)
    assert "googleapis" not in err.message


def test_search_pages_are_followed_with_the_provider_token_and_bounded(disc):
    settings, engine, gaming, _ = disc
    provider = YouTubeProvider(cfg(settings), FixtureTransport(FIXTURE))
    guard = QuotaGuard(engine, cfg(settings), "FIXTURE")
    first = provider.search(SearchQuery("gaming", 3), None, guard)
    second = provider.search(SearchQuery("gaming", 3), first.next_page_token, guard)
    assert [h.position for h in first.hits] == [0, 1, 2] and first.next_page_token
    assert not {h.external_id for h in first.hits} & {h.external_id for h in second.hits}
    assert len(provider.search(SearchQuery("gaming", 500), None, guard).hits) <= cfg(settings).limits.max_results_per_page


# -- quota ledger ------------------------------------------------------------------------------


def test_every_request_is_booked_before_it_is_sent_and_settled_after(disc):
    settings, engine, gaming, _ = disc
    profile = make_profile(settings, engine, gaming)
    run_id, _ = run_now(settings, engine, gaming, profile["id"])
    ledger = rows(engine, QuotaLedgerEntry, QuotaLedgerEntry.run_id == run_id)
    assert {r["outcome"] for r in ledger} == {"OK"} and all(r["settled_at"] for r in ledger)
    assert {r["operation"] for r in ledger} == {"search.list", "videos.list", "channels.list", "playlistItems.list"}
    search = [r for r in ledger if r["operation"] == "search.list"]
    assert len(search) == 1 and search[0]["bucket"] == "SEARCH" and search[0]["units"] == 1
    assert all(r["credential"] == "FIXTURE" and r["cost_source"] == "youtube-quota-2026-11-23" for r in ledger)
    assert all(r["account_id"] == gaming.id and r["profile_id"] == profile["id"] for r in ledger)


def test_quota_is_not_money_and_a_provider_quota_answer_stops_the_day(disc):
    settings, engine, gaming, _ = disc
    profile = make_profile(settings, engine, gaming, queries=["quota test"])
    run_id, _ = None, None
    run = svc.start_run(engine, settings, gaming, profile["id"], actor="ui")
    with pytest.raises(runs.RunFailed) as exc:
        executor_for(engine, settings, run["id"]).execute(run["id"])
    assert exc.value.code == "PROVIDER_QUOTA_EXHAUSTED"
    [failed] = rows(engine, DiscoveryRun, DiscoveryRun.id == run["id"])
    assert failed["state"] == "FAILED" and failed["error_code"] == "PROVIDER_QUOTA_EXHAUSTED"
    assert "quotaExceeded" not in (failed["error_message"] or "")            # Factory wording only
    # Google said stop: the next request is refused before it is sent, for every profile.
    other = make_profile(settings, engine, gaming, name="Other", queries=["gaming"])
    with pytest.raises(runs.RunError) as refused:
        svc.start_run(engine, settings, gaming, other["id"], actor="ui")
    assert refused.value.code == "PROVIDER_QUOTA_EXHAUSTED"
    assert count(engine, AICall) == 0


def test_factory_allowance_and_profile_allocation_are_hard_stops(disc):
    settings, engine, gaming, _ = disc
    c = cfg(settings)
    guard = QuotaGuard(engine, c, "FIXTURE", profile_id="P" * 26, search_allocation=2)
    for _ in range(2):
        with guard.request("search.list") as ticket:
            ticket.settle("OK", http_status=200)
    with pytest.raises(QuotaRefused) as exc, guard.request("search.list"):
        pass
    assert exc.value.code == "PROFILE_ALLOCATION_EXHAUSTED"
    with engine.connect() as conn:
        assert search_calls_left(conn, c, datetime.now(UTC), "P" * 26, 2) == (0, "PROFILE_ALLOCATION_EXHAUSTED")
        status = bucket_status(conn, c, datetime.now(UTC))
    assert status["buckets"]["SEARCH"]["used"] == 2 and status["time_zone"] == "America/Los_Angeles"
    # A request that provably never left the machine costs nothing.
    with guard.request("videos.list") as ticket:
        ticket.settle("NOT_SENT")
    [not_sent] = rows(engine, QuotaLedgerEntry, QuotaLedgerEntry.outcome == "NOT_SENT")
    assert not_sent["units"] == 0


def test_two_runs_can_never_both_spend_the_last_search_call(disc):
    settings, engine, gaming, _ = disc
    c = cfg(settings)
    guard_args = {"profile_id": "Q" * 26, "search_allocation": 1}
    results: list[str] = []
    barrier = threading.Barrier(5)

    def take():
        local = make_engine(settings.db_url)
        try:
            barrier.wait()
            with QuotaGuard(local, c, "FIXTURE", **guard_args).request("search.list") as ticket:
                ticket.settle("OK")
            results.append("sent")
        except QuotaRefused as exc:
            results.append(exc.code)
        finally:
            local.dispose()

    threads = [threading.Thread(target=take) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert sorted(results) == ["PROFILE_ALLOCATION_EXHAUSTED"] * 4 + ["sent"]


def test_quota_day_follows_pacific_time(disc):
    settings, *_ = disc
    assert quota_day(cfg(settings), datetime(2026, 10, 6, 6, 59, tzinfo=UTC)) == "2026-10-05"   # 23:59 PDT
    assert quota_day(cfg(settings), datetime(2026, 10, 6, 7, 0, tzinfo=UTC)) == "2026-10-06"


def test_start_is_refused_without_a_key_or_quota_and_the_plan_is_trimmed(disc, monkeypatch):
    settings, engine, gaming, _ = disc
    profile = make_profile(settings, engine, gaming, queries=["gaming", "speedrun", "retro"],
                           daily_search_allocation=3)
    no_fixture = settings.model_copy(update={"youtube_fixture_file": None})
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    monkeypatch.setattr("factory.backend.discovery.youtube.credential_source",
                        lambda *a: __import__("factory.backend.ai.providers", fromlist=["x"]).CredentialSource.NONE)
    with pytest.raises(runs.RunError) as exc:
        svc.start_run(engine, no_fixture, gaming, profile["id"], actor="ui")
    assert exc.value.code == "NO_CREDENTIAL" and count(engine, DiscoveryRun) == 0
    guard = QuotaGuard(engine, cfg(settings), "FIXTURE", profile_id=profile["id"], search_allocation=3)
    with guard.request("search.list") as ticket:                 # one of the three calls already used today
        ticket.settle("OK")
    run_id, _ = run_now(settings, engine, gaming, profile["id"])
    [run] = rows(engine, DiscoveryRun, DiscoveryRun.id == run_id)
    assert run["counts"]["search_calls"] == 2
    assert {"code": "SEARCH_PLAN_TRIMMED", "params": {"planned": 3, "allowed": 2, "reason": None}} in run["warnings"]
    with pytest.raises(runs.RunError) as exc:
        svc.start_run(engine, settings, gaming, profile["id"], actor="ui")
    assert exc.value.code == "PROFILE_ALLOCATION_EXHAUSTED"


# -- Source-level dedup and rights -------------------------------------------------------------


def test_one_source_per_video_with_one_event_per_run_and_account(disc):
    settings, engine, gaming, food = disc
    p1 = make_profile(settings, engine, gaming, queries=["gaming", "speedrun"])
    run1, _ = run_now(settings, engine, gaming, p1["id"])
    first_count = count(engine, Source)
    run2, _ = run_now(settings, engine, gaming, p1["id"])
    p2 = make_profile(settings, engine, food, queries=["gaming"], daily_search_allocation=5)
    run3, _ = run_now(settings, engine, food, p2["id"])
    assert count(engine, Source) == first_count                               # nothing duplicated
    shared = rows(engine, Source, Source.external_id == "fxVideo0003")[0]
    events = rows(engine, DiscoveryEvent, DiscoveryEvent.source_id == shared["id"])
    assert sorted((e["run_id"], e["account_id"]) for e in events) == sorted(
        [(run1, gaming.id), (run2, gaming.id), (run3, food.id)])
    found_by_both = [e for e in events if e["run_id"] == run1][0]
    assert found_by_both["matched_queries"] == ["gaming", "speedrun"]     # one event, both queries
    assert "content_account_id" not in Source.__table__.c and "account_id" not in Source.__table__.c
    assert shared["version"] >= 4 and shared["first_seen_at"] <= shared["fetched_at"]


def test_concurrent_discovery_of_the_same_video_creates_one_source(disc):
    settings, engine, *_ = disc
    ids: list[str] = []
    barrier = threading.Barrier(4)

    def insert():
        local = make_engine(settings.db_url)
        try:
            barrier.wait()
            with write_transaction(local) as conn:
                row = sources.ensure_source(conn, provider="YOUTUBE", external_id="raceRace001",
                                            canonical_url="https://www.youtube.com/watch?v=raceRace001",
                                            now=datetime.now(UTC))
                ids.append(row.id)
        finally:
            local.dispose()

    threads = [threading.Thread(target=insert) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert len(set(ids)) == 1 and count(engine, Source, Source.external_id == "raceRace001") == 1


def test_rights_stay_unknown_and_the_licence_is_only_evidence(disc):
    settings, engine, gaming, _ = disc
    profile = make_profile(settings, engine, gaming)
    run_now(settings, engine, gaming, profile["id"])
    assert {s["rights_status"] for s in rows(engine, Source)} == {"UNKNOWN"}
    [cc] = rows(engine, Source, Source.external_id == "fxVideo0003")
    assert cc["rights_evidence"]["license"] == "creativeCommon"
    assert cc["rights_evidence"]["kind"] == "PROVIDER_REPORTED_LICENCE"
    [gone] = rows(engine, Source, Source.external_id == "fxGone00001")
    assert gone["metadata_state"] == "UNAVAILABLE" and gone["title"] is None and gone["rights_status"] == "UNKNOWN"


# -- ranking ------------------------------------------------------------------------------------


def _video(views, published, vid="aaaaaaaaaaa"):
    return VideoMetadata(external_id=vid, title="t", description=None, channel_id="UC" + "a" * 22,
                         channel_title="c", published_at=published, duration_us=None, views=views, likes=None,
                         comments=None)


def _baseline(n, views, age_days=30):
    return [VideoStats(f"b{i:010d}", NOW - timedelta(days=age_days + i), views) for i in range(n)]


def test_channel_outlier_needs_evidence_and_never_divides_by_zero(migrated):
    rc = ranking_config(migrated.configs_dir)
    old = NOW - timedelta(days=3)
    ok = channel_outlier(rc, _video(30_000, old), _baseline(6, 10_000), NOW)
    assert (ok.status, ok.level, ok.value) == ("OK", "HIGH", 3.0)
    cases = {
        "VIEWS_NOT_REPORTED": channel_outlier(rc, _video(None, old), _baseline(6, 10), NOW),
        "NO_PUBLISH_TIME": channel_outlier(rc, _video(10, None), _baseline(6, 10), NOW),
        "TOO_NEW": channel_outlier(rc, _video(10**9, NOW - timedelta(hours=2)), _baseline(6, 10), NOW),
        "NO_CHANNEL_BASELINE": channel_outlier(rc, _video(10, old), None, NOW),
        "CHANNEL_BASELINE_TOO_SMALL": channel_outlier(rc, _video(10, old), _baseline(4, 10), NOW),
        "CHANNEL_BASELINE_ZERO": channel_outlier(rc, _video(10, old), _baseline(6, 0), NOW),
    }
    for code, comp in cases.items():
        assert comp.status == "INSUFFICIENT_DATA" and comp.value is None and comp.reasons[0]["code"] == code


def _aged(hours, views):
    return [VideoStats(f"b{i:010d}", NOW - timedelta(hours=h), views) for i, h in enumerate(hours)]


def test_velocity_is_honest_with_one_observation_and_reports_a_trend_with_two(migrated):
    rc = ranking_config(migrated.configs_dir)
    published = NOW - timedelta(hours=48)
    similar = _aged([36, 40, 44, 52, 60, 70], 2400)              # ages within 48 / 1.5 .. 48 x 1.5
    one = velocity(rc, _video(4800, published), similar, None, NOW)
    assert one.status == "OK" and one.inputs["observations"] == 1
    assert one.reasons[0]["params"]["method"] == "SINCE_UPLOAD_SIMILAR_AGE" and len(one.reasons) == 1
    two = velocity(rc, _video(4800, published), similar, Previous(NOW - timedelta(hours=2), 3000), NOW)
    assert two.inputs["observations"] == 2 and two.reasons[-1]["code"] == "RISING_SINCE_LAST_SEEN"
    too_new = velocity(rc, _video(10**9, NOW - timedelta(hours=1)), _baseline(6, 100), None, NOW)
    assert too_new.status == "INSUFFICIENT_DATA" and too_new.reasons[0]["code"] == "TOO_NEW"
    dropped = velocity(rc, _video(100, published), similar, Previous(NOW - timedelta(hours=2), 500), NOW)
    assert dropped.inputs["observations"] == 1                 # a count that went down is not a trend


def test_velocity_compares_only_uploads_of_a_similar_age(migrated):
    rc = ranking_config(migrated.configs_dir)
    # Every upload of this channel gets 10,000 views on its first day and nothing after. A new upload that
    # does exactly the same is not "fast": month-old uploads must not be its yardstick.
    every_2_days = _aged([48 * k for k in range(1, 21)], 10_000)
    day_old = velocity(rc, _video(10_000, NOW - timedelta(hours=24)), every_2_days, None, NOW)
    assert day_old.status == "INSUFFICIENT_DATA" and day_old.reasons[0]["code"] == "NO_SIMILAR_AGE_BASELINE"
    twice_a_day = _aged([12 * k for k in range(1, 41)], 10_000)
    typical = velocity(rc, _video(10_000, NOW - timedelta(hours=72)), twice_a_day, None, NOW)
    assert typical.status == "OK" and typical.level == "LOW"
    fast = velocity(rc, _video(50_000, NOW - timedelta(hours=72)), twice_a_day, None, NOW)
    assert fast.level == "HIGH"


def test_order_score_is_bounded_and_missing_components_count_as_zero(migrated):
    rc = ranking_config(migrated.configs_dir)
    huge = order_score(rc, [("CHANNEL_OUTLIER", "OK", 10**9), ("VELOCITY", "OK", 10**9)])
    assert huge < rc.weights["CHANNEL_OUTLIER"] + rc.weights["VELOCITY"] <= 1.0
    full = order_score(rc, [("CHANNEL_OUTLIER", "OK", 3.0), ("VELOCITY", "OK", 3.0),
                            ("NICHE_RELEVANCE", "OK", 80.0), ("SHORT_POTENTIAL", "OK", 80.0)])
    thin = order_score(rc, [("CHANNEL_OUTLIER", "OK", 3.0), ("VELOCITY", "INSUFFICIENT_DATA", None)])
    assert 0 <= thin < full <= 1


def test_ai_ranking_is_not_computed_when_paid_ai_is_off(disc):
    settings, engine, gaming, _ = disc
    profile = make_profile(settings, engine, gaming)
    run_id, _ = run_now(settings, engine, gaming, profile["id"])      # default route: AnyModel, paid, no key
    [run] = rows(engine, DiscoveryRun, DiscoveryRun.id == run_id)
    assert run["state"] == "COMPLETED" and run["ranking"]["ai_state"] == "NOT_RUN"
    ai = rows(engine, SourceScore, SourceScore.run_id == run_id, SourceScore.score_kind == "NICHE_RELEVANCE")
    assert ai and {s["status"] for s in ai} == {"NOT_COMPUTED"} and {s["value"] for s in ai} == {None}
    assert count(engine, AICall) == 0


def test_ai_ranking_with_the_mock_belongs_to_the_run_and_is_metadata_only(disc):
    settings, engine, gaming, _ = disc
    set_role_model(engine, settings.configs_dir, "BULK_FILTER", "mock-chat", actor="cli", provider="mock")
    profile = make_profile(settings, engine, gaming)
    run_id, _ = run_now(settings, engine, gaming, profile["id"])
    [run] = rows(engine, DiscoveryRun, DiscoveryRun.id == run_id)
    assert run["ranking"]["ai_state"] == "COMPLETED" and run["ranking"]["ai_calls"] == 1
    [call] = rows(engine, AICall)
    assert (call["owner_scope"], call["discovery_run_id"], call["account_id"]) == ("DISCOVERY_RUN", run_id, gaming.id)
    ai = rows(engine, SourceScore, SourceScore.run_id == run_id, SourceScore.score_kind.in_(
        ["NICHE_RELEVANCE", "SHORT_POTENTIAL"]))
    assert {s["status"] for s in ai} == {"OK"} and {s["inputs_ref"] for s in ai} == {"METADATA_ONLY"}
    assert {s["account_id"] for s in ai} == {gaming.id} and {s["ai_call_id"] for s in ai} == {call["id"]}
    metric = rows(engine, SourceScore, SourceScore.run_id == run_id, SourceScore.score_kind == "CHANNEL_OUTLIER")
    assert {s["account_id"] for s in metric} == {None}                     # account-independent
    assert all(s["expires_at"] <= s["computed_at"] + timedelta(days=30, minutes=1) for s in ai + metric)


# -- runs: failures, retries, cancel ------------------------------------------------------------


def test_transient_errors_retry_through_the_queue_then_fail(disc):
    settings, engine, gaming, _ = disc
    profile = make_profile(settings, engine, gaming, queries=["rate test"])
    run = svc.start_run(engine, settings, gaming, profile["id"], actor="ui")
    with pytest.raises(runs.RunRetry):
        executor_for(engine, settings, run["id"], attempt=1, max_attempts=2).execute(run["id"])
    assert rows(engine, DiscoveryRun, DiscoveryRun.id == run["id"])[0]["state"] == "RUNNING"
    with pytest.raises(runs.RunFailed):
        executor_for(engine, settings, run["id"], attempt=2, max_attempts=2).execute(run["id"])
    [failed] = rows(engine, DiscoveryRun, DiscoveryRun.id == run["id"])
    assert (failed["state"], failed["error_code"], failed["attempts"]) == ("FAILED", "RATE_LIMITED", 2)


def test_a_cancelled_run_writes_nothing_more(disc):
    settings, engine, gaming, _ = disc
    profile = make_profile(settings, engine, gaming)
    run = svc.start_run(engine, settings, gaming, profile["id"], actor="ui")
    from factory.backend.jobs.queue import JobQueue

    booked = {}

    def cancel_during_work():
        runs.cancel_run(engine, JobQueue(engine), account_id=gaming.id, run_id=run["id"], actor="ui")
        booked["at_cancel"] = count(engine, QuotaLedgerEntry)

    calls = {"n": 0}

    def check():
        calls["n"] += 1
        if calls["n"] == 2:
            cancel_during_work()

    result = executor_for(engine, settings, run["id"], check_cancelled=check).execute(run["id"])
    assert result["skipped"] is True
    [cancelled] = rows(engine, DiscoveryRun, DiscoveryRun.id == run["id"])
    assert cancelled["state"] == "CANCELLED" and count(engine, DiscoveryEvent) == 0
    assert count(engine, QuotaLedgerEntry) == booked["at_cancel"]            # no request booked after the cancel
    assert rows(engine, Job, Job.id == cancelled["job_id"])[0]["state"] == "CANCELLED"
    assert [r["action"] for r in rows(engine, AuditLog) if r["entity_type"] == "DISCOVERY_RUN"] == [
        "discovery.run.start", "discovery.run.cancel"]


def test_run_and_job_are_created_together_and_a_second_start_is_refused(disc):
    settings, engine, gaming, _ = disc
    profile = make_profile(settings, engine, gaming)
    run = svc.start_run(engine, settings, gaming, profile["id"], actor="ui")
    [job] = rows(engine, Job)
    assert (job["stage"], job["resource_class"], job["payload"]) == ("discovery.run", "NET", {"run_id": run["id"]})
    assert job["account_id"] == gaming.id and run["state"] == "QUEUED"
    with pytest.raises(runs.RunError) as exc:
        svc.start_run(engine, settings, gaming, profile["id"], actor="ui")
    assert exc.value.code == "RUN_IN_PROGRESS"


def test_a_run_whose_job_died_is_closed_by_maintenance(disc):
    settings, engine, gaming, _ = disc
    from factory.backend.discovery.maintenance import run_once

    profile = make_profile(settings, engine, gaming)
    run = svc.start_run(engine, settings, gaming, profile["id"], actor="ui")
    with write_transaction(engine) as conn:
        conn.execute(Job.__table__.update().values(state="DEAD_LETTER"))
    assert run_once(settings, engine)["closed_runs"] == 1
    [closed] = rows(engine, DiscoveryRun, DiscoveryRun.id == run["id"])
    assert (closed["state"], closed["error_code"]) == ("FAILED", "WORKER_STOPPED")


def test_resume_after_a_stop_between_results_and_ranking(disc):
    settings, engine, gaming, _ = disc
    profile = make_profile(settings, engine, gaming)
    run = svc.start_run(engine, settings, gaming, profile["id"], actor="ui")

    class Stop(Exception):
        pass

    def broken_rank(self, row):
        raise Stop()

    original = runs.Executor._rank
    runs.Executor._rank = broken_rank
    try:
        with pytest.raises(Stop):
            executor_for(engine, settings, run["id"]).execute(run["id"])
    finally:
        runs.Executor._rank = original
    events_before = count(engine, DiscoveryEvent)
    executor_for(engine, settings, run["id"], attempt=2).execute(run["id"])
    assert count(engine, DiscoveryEvent) == events_before            # results not fetched or written twice
    assert rows(engine, DiscoveryRun, DiscoveryRun.id == run["id"])[0]["state"] == "COMPLETED"


# -- retries never repeat quota or paid work ------------------------------------------------------


def test_a_retry_after_a_metadata_error_does_not_search_again(disc, monkeypatch):
    settings, engine, gaming, _ = disc
    profile = make_profile(settings, engine, gaming, queries=["gaming", "speedrun"])
    run = svc.start_run(engine, settings, gaming, profile["id"], actor="ui")
    real, failures = runs.build_provider, {"left": 1}

    def flaky_videos_list(c, fixture):
        provider = real(c, fixture)
        videos = provider.videos

        def first_call_fails(ids, guard):
            if failures["left"]:
                failures["left"] -= 1
                raise ProviderError("UNAVAILABLE", "backend error", transient=True)
            return videos(ids, guard)

        provider.videos = first_call_fails
        return provider

    monkeypatch.setattr(runs, "build_provider", flaky_videos_list)
    with pytest.raises(runs.RunRetry):
        executor_for(engine, settings, run["id"], attempt=1, max_attempts=3).execute(run["id"])
    [waiting] = rows(engine, DiscoveryRun, DiscoveryRun.id == run["id"])
    checkpoint = waiting["search_checkpoint"]
    assert waiting["state"] == "RUNNING" and checkpoint["search_calls"] == 2
    assert {k for c in checkpoint["candidates"] for k in c} == {"id", "q", "page", "pos", "matched"}  # IDs only
    searches = count(engine, QuotaLedgerEntry, QuotaLedgerEntry.bucket == "SEARCH")
    executor_for(engine, settings, run["id"], attempt=2, max_attempts=3).execute(run["id"])
    assert count(engine, QuotaLedgerEntry, QuotaLedgerEntry.bucket == "SEARCH") == searches == 2
    [done] = rows(engine, DiscoveryRun, DiscoveryRun.id == run["id"])
    assert done["state"] == "COMPLETED" and done["search_checkpoint"] is None
    assert done["counts"]["search_calls"] == 2 and done["counts"]["kept"] > 0
    assert "RETRYING" in [w["code"] for w in done["warnings"]]


def test_a_retry_after_an_interrupted_search_continues_where_it_stopped(disc, monkeypatch):
    settings, engine, gaming, _ = disc
    profile = make_profile(settings, engine, gaming, queries=["gaming", "speedrun"])
    run = svc.start_run(engine, settings, gaming, profile["id"], actor="ui")
    real, searched = runs.build_provider, []

    def busy_on_the_second_search(c, fixture):
        provider = real(c, fixture)
        search = provider.search

        def interrupted(query, token, guard):
            searched.append(query.text)
            if len(searched) == 2:
                raise OperationalError("BEGIN IMMEDIATE", {}, Exception("database is locked"))
            return search(query, token, guard)

        provider.search = interrupted
        return provider

    monkeypatch.setattr(runs, "build_provider", busy_on_the_second_search)
    with pytest.raises(OperationalError):
        executor_for(engine, settings, run["id"], attempt=1, max_attempts=3).execute(run["id"])
    [waiting] = rows(engine, DiscoveryRun, DiscoveryRun.id == run["id"])
    checkpoint = waiting["search_checkpoint"]
    assert (checkpoint["complete"], checkpoint["search_calls"], checkpoint["pages_done"]) == (False, 1, [[0, 0]])
    executor_for(engine, settings, run["id"], attempt=2, max_attempts=3).execute(run["id"])
    assert searched == ["gaming", "speedrun", "speedrun"]                 # "gaming" is not searched again
    assert count(engine, QuotaLedgerEntry, QuotaLedgerEntry.bucket == "SEARCH") == 2
    [done] = rows(engine, DiscoveryRun, DiscoveryRun.id == run["id"])
    assert (done["state"], done["counts"]["search_calls"]) == ("COMPLETED", 2)


@pytest.mark.parametrize("failing, code, warning", [
    ("broken test", "UNAVAILABLE", "SEARCH_STOPPED_EARLY"),
    ("quota test", "PROVIDER_QUOTA_EXHAUSTED", "QUOTA_STOPPED_EARLY"),
])
def test_a_search_that_fails_after_others_keeps_what_was_found(disc, failing, code, warning):
    settings, engine, gaming, _ = disc
    profile = make_profile(settings, engine, gaming, queries=["gaming", failing])
    run_id, result = run_now(settings, engine, gaming, profile["id"])
    [done] = rows(engine, DiscoveryRun, DiscoveryRun.id == run_id)
    assert (result["state"], done["state"]) == ("COMPLETED", "COMPLETED")
    [w] = [w for w in done["warnings"] if w["code"] == warning]
    assert w["params"] == {"code": code, "search_calls": 1}
    assert done["counts"]["search_calls"] == 1 and done["counts"]["kept"] > 0
    assert count(engine, DiscoveryEvent, DiscoveryEvent.run_id == run_id) == done["counts"]["candidates"]


def test_channel_details_that_fail_leave_a_warning_not_a_failed_run(disc, monkeypatch):
    settings, engine, gaming, _ = disc
    profile = make_profile(settings, engine, gaming)
    real = runs.build_provider

    def no_channels(c, fixture):
        provider = real(c, fixture)

        def refuse(ids, guard):
            raise ProviderError("UNAVAILABLE", "backend error", transient=True)

        provider.channels = refuse
        return provider

    monkeypatch.setattr(runs, "build_provider", no_channels)
    run_id, _ = run_now(settings, engine, gaming, profile["id"])
    [done] = rows(engine, DiscoveryRun, DiscoveryRun.id == run_id)
    assert done["state"] == "COMPLETED" and done["counts"]["kept"] > 0
    assert {"code": "CHANNELS_UNAVAILABLE", "params": {"code": "UNAVAILABLE"}} in done["warnings"]


def test_a_retry_with_no_search_calls_left_keeps_the_checkpointed_results(disc, monkeypatch):
    settings, engine, gaming, _ = disc
    profile = make_profile(settings, engine, gaming, queries=["gaming", "speedrun"], daily_search_allocation=2)
    run = svc.start_run(engine, settings, gaming, profile["id"], actor="ui")
    real, searched = runs.build_provider, []

    def stopped_while_the_second_call_is_out(c, fixture):
        provider = real(c, fixture)
        search = provider.search

        def interrupted(query, token, guard):
            searched.append(query.text)
            answer = search(query, token, guard)                         # booked and answered ...
            if len(searched) == 2:
                raise OperationalError("UPDATE", {}, Exception("database is locked"))   # ... never checkpointed
            return answer

        provider.search = interrupted
        return provider

    monkeypatch.setattr(runs, "build_provider", stopped_while_the_second_call_is_out)
    with pytest.raises(OperationalError):
        executor_for(engine, settings, run["id"], attempt=1, max_attempts=3).execute(run["id"])
    executor_for(engine, settings, run["id"], attempt=2, max_attempts=3).execute(run["id"])
    assert searched == ["gaming", "speedrun"]                            # the allocation is used up: no third call
    assert count(engine, QuotaLedgerEntry, QuotaLedgerEntry.bucket == "SEARCH") == 2
    [done] = rows(engine, DiscoveryRun, DiscoveryRun.id == run["id"])
    assert done["state"] == "COMPLETED" and done["counts"]["search_calls"] == 1 and done["counts"]["kept"] > 0
    [w] = [w for w in done["warnings"] if w["code"] == "QUOTA_STOPPED_EARLY"]
    assert w["params"] == {"code": "PROFILE_ALLOCATION_EXHAUSTED", "search_calls": 1}


def test_a_run_without_hits_is_not_searched_again_on_retry(disc, monkeypatch):
    settings, engine, gaming, _ = disc
    profile = make_profile(settings, engine, gaming, queries=["nothing here"])
    run = svc.start_run(engine, settings, gaming, profile["id"], actor="ui")
    original, failures = runs.Executor._finish, {"left": 1}

    def busy_once(self, run_id, outcome):
        if failures["left"]:
            failures["left"] -= 1
            raise OperationalError("BEGIN IMMEDIATE", {}, Exception("database is locked"))
        return original(self, run_id, outcome)

    monkeypatch.setattr(runs.Executor, "_finish", busy_once)
    with pytest.raises(OperationalError):
        executor_for(engine, settings, run["id"]).execute(run["id"])
    executor_for(engine, settings, run["id"], attempt=2).execute(run["id"])
    assert count(engine, QuotaLedgerEntry, QuotaLedgerEntry.bucket == "SEARCH") == 1
    [done] = rows(engine, DiscoveryRun, DiscoveryRun.id == run["id"])
    assert (done["state"], done["counts"]["search_calls"], done["counts"]["candidates"]) == ("COMPLETED", 1, 0)


def test_a_run_cancelled_after_its_results_sends_no_ai_call(disc, monkeypatch):
    settings, engine, gaming, _ = disc
    from factory.backend.jobs.queue import JobQueue

    set_role_model(engine, settings.configs_dir, "BULK_FILTER", "mock-chat", actor="cli", provider="mock")
    profile = make_profile(settings, engine, gaming)
    run = svc.start_run(engine, settings, gaming, profile["id"], actor="ui")
    original = runs.Executor._write_results

    def write_then_cancel(self, row, fetched):
        original(self, row, fetched)
        runs.cancel_run(engine, JobQueue(engine), account_id=gaming.id, run_id=row.id, actor="ui")

    monkeypatch.setattr(runs.Executor, "_write_results", write_then_cancel)
    sent = []
    monkeypatch.setattr(MockAIProvider, "complete", lambda self, *a, **k: sent.append(a) or pytest.fail("sent"))
    assert executor_for(engine, settings, run["id"]).execute(run["id"])["skipped"] is True
    assert sent == [] and count(engine, AICall) == 0
    assert rows(engine, DiscoveryRun, DiscoveryRun.id == run["id"])[0]["state"] == "CANCELLED"


def test_an_ai_batch_that_may_have_run_is_never_sent_again(disc, monkeypatch):
    settings, engine, gaming, _ = disc
    set_role_model(engine, settings.configs_dir, "BULK_FILTER", "mock-chat", actor="cli", provider="mock")
    profile = make_profile(settings, engine, gaming)
    run = svc.start_run(engine, settings, gaming, profile["id"], actor="ui")

    class WorkerKilled(BaseException):            # nothing in the worker catches it, like a killed process
        pass

    sent = []

    def killed_while_the_request_is_out(self, model_id, request, *, structured_output=False):
        sent.append(model_id)
        raise WorkerKilled()

    monkeypatch.setattr(MockAIProvider, "complete", killed_while_the_request_is_out)
    with pytest.raises(WorkerKilled):
        executor_for(engine, settings, run["id"]).execute(run["id"])
    [call] = rows(engine, AICall)
    assert call["state"] == "SUBMITTING" and call["subject_key"] and len(sent) == 1
    executor_for(engine, settings, run["id"], attempt=2).execute(run["id"])     # would raise WorkerKilled if it resent
    assert len(sent) == 1
    [call] = rows(engine, AICall)
    assert (call["state"], call["error_class"]) == ("OUTCOME_UNKNOWN", "INTERRUPTED")
    [done] = rows(engine, DiscoveryRun, DiscoveryRun.id == run["id"])
    assert done["state"] == "COMPLETED"
    assert (done["ranking"]["ai_state"], done["ranking"]["ai_reason"], done["ranking"]["ai_calls"]) == (
        "NOT_RUN", "AI_NOT_REPEATED", 1)
    ai = rows(engine, SourceScore, SourceScore.run_id == run["id"], SourceScore.score_kind == "NICHE_RELEVANCE")
    assert ai and {s["status"] for s in ai} == {"NOT_COMPUTED"}
    assert {s["reasons"][0]["code"] for s in ai} == {"AI_NOT_REPEATED"}


def test_a_stop_after_ai_ranking_keeps_its_scores_and_calls_nothing_again(disc, monkeypatch):
    settings, engine, gaming, _ = disc
    set_role_model(engine, settings.configs_dir, "BULK_FILTER", "mock-chat", actor="cli", provider="mock")
    profile = make_profile(settings, engine, gaming)
    run = svc.start_run(engine, settings, gaming, profile["id"], actor="ui")

    class Stop(Exception):
        pass

    original = runs.Executor._finish

    def stop(self, run_id, outcome):
        raise Stop()

    monkeypatch.setattr(runs.Executor, "_finish", stop)
    with pytest.raises(Stop):
        executor_for(engine, settings, run["id"]).execute(run["id"])
    judged = rows(engine, SourceScore, SourceScore.run_id == run["id"], SourceScore.score_kind == "NICHE_RELEVANCE")
    assert judged and {s["status"] for s in judged} == {"OK"}           # stored per batch, before the end
    monkeypatch.setattr(runs.Executor, "_finish", original)
    executor_for(engine, settings, run["id"], attempt=2).execute(run["id"])
    assert count(engine, AICall) == 1
    again = rows(engine, SourceScore, SourceScore.run_id == run["id"], SourceScore.score_kind == "NICHE_RELEVANCE")
    assert {s["id"] for s in again} == {s["id"] for s in judged}
    [done] = rows(engine, DiscoveryRun, DiscoveryRun.id == run["id"])
    assert (done["state"], done["ranking"]["ai_state"], done["ranking"]["ai_calls"]) == ("COMPLETED", "COMPLETED", 1)


def test_no_search_is_spent_when_the_metadata_units_are_used_up(disc):
    settings, engine, gaming, _ = disc
    c = cfg(settings)
    profile = make_profile(settings, engine, gaming)
    now = datetime.now(UTC)
    with write_transaction(engine) as conn:
        conn.execute(QuotaLedgerEntry.__table__.insert().values(
            id=new_ulid(), provider="YOUTUBE", bucket="DEFAULT", operation="videos.list",
            units=c.buckets["DEFAULT"].factory_allowance_per_day, quota_day=quota_day(c, now), credential="FIXTURE",
            cost_source=c.api.facts_version, outcome="OK", created_at=now))
    with engine.connect() as conn:
        assert search_calls_left(conn, c, now, profile["id"], 10) == (0, "FACTORY_ALLOWANCE_EXHAUSTED")
    with pytest.raises(runs.RunError) as refused:
        svc.start_run(engine, settings, gaming, profile["id"], actor="ui")
    assert refused.value.code == "FACTORY_ALLOWANCE_EXHAUSTED"
    assert count(engine, QuotaLedgerEntry, QuotaLedgerEntry.bucket == "SEARCH") == 0


def test_a_run_that_is_no_longer_running_books_no_quota(disc):
    settings, engine, gaming, _ = disc
    from factory.backend.jobs.queue import JobQueue

    profile = make_profile(settings, engine, gaming)
    run = svc.start_run(engine, settings, gaming, profile["id"], actor="ui")
    token = hold_run_job(engine, run["id"])
    runs.cancel_run(engine, JobQueue(engine), account_id=gaming.id, run_id=run["id"], actor="ui")
    guard = QuotaGuard(engine, cfg(settings), "FIXTURE", run_id=run["id"], profile_id=profile["id"],
                       account_id=gaming.id, search_allocation=10, lease_token=token)
    with pytest.raises(RunStopped), guard.request("search.list"):
        pytest.fail("a cancelled run must not send")
    assert count(engine, QuotaLedgerEntry) == 0


def test_cancelling_a_run_settles_its_open_ai_calls(disc):
    settings, engine, gaming, _ = disc
    from factory.backend.jobs.queue import JobQueue

    profile = make_profile(settings, engine, gaming)
    run = svc.start_run(engine, settings, gaming, profile["id"], actor="ui")
    now = datetime.now(UTC)
    with write_transaction(engine) as conn:
        for state in ("RESERVED", "SUBMITTING"):
            conn.execute(AICall.__table__.insert().values(
                id=new_ulid(), provider="mock", model="mock-chat", role="BULK_FILTER", owner_scope="DISCOVERY_RUN",
                discovery_run_id=run["id"], account_id=gaming.id, route_position=0, state=state, success=False,
                subject_key=state.lower(), created_at=now))
    runs.cancel_run(engine, JobQueue(engine), account_id=gaming.id, run_id=run["id"], actor="ui")
    states = {c["subject_key"]: (c["state"], c["error_class"]) for c in rows(engine, AICall)}
    assert states == {"reserved": ("DEFINITE_FAILURE", "NOT_SENT"), "submitting": ("OUTCOME_UNKNOWN", "INTERRUPTED")}


def test_searching_stops_once_the_candidate_limit_is_reached(disc):
    settings, engine, gaming, _ = disc
    profile = make_profile(settings, engine, gaming, queries=["gaming", "speedrun"])
    run = svc.start_run(engine, settings, gaming, profile["id"], actor="ui")
    executor = executor_for(engine, settings, run["id"])
    executor.cfg = executor.cfg.model_copy(update={
        "limits": executor.cfg.limits.model_copy(update={"max_candidates_per_run": 2})})
    executor.execute(run["id"])
    [done] = rows(engine, DiscoveryRun, DiscoveryRun.id == run["id"])
    assert (done["counts"]["search_calls"], done["counts"]["candidates"]) == (1, 2)
    assert count(engine, QuotaLedgerEntry, QuotaLedgerEntry.bucket == "SEARCH") == 1
    assert "CANDIDATE_LIMIT" in [w["code"] for w in done["warnings"]]


def test_a_trend_never_outlives_the_older_snapshot_it_was_computed_from(disc):
    settings, engine, gaming, _ = disc
    profile = make_profile(settings, engine, gaming)
    days = cfg(settings).retention.days
    run_ids = []
    for at in (NOW - timedelta(days=2), NOW):
        run = runs.start_run(engine, settings, account_id=gaming.id, profile_id=profile["id"],
                             account_niche=gaming.niche, account_time_zone=gaming.time_zone, trigger="MANUAL",
                             actor="ui", now=at)
        executor_for(engine, settings, run["id"], clock=lambda at=at: at).execute(run["id"])
        run_ids.append(run["id"])
    older = {s["source_id"]: s["retain_until"]
             for s in rows(engine, SourceMetricSnapshot, SourceMetricSnapshot.run_id == run_ids[0])}
    latest = rows(engine, SourceScore, SourceScore.run_id == run_ids[1], SourceScore.score_kind == "VELOCITY")
    trends = [s for s in latest if (s["inputs"] or {}).get("observations") == 2]
    assert trends
    for s in trends:
        assert s["expires_at"] == older[s["source_id"]] < s["computed_at"] + timedelta(days=days)
    for s in rows(engine, SourceScore, SourceScore.run_id == run_ids[1], SourceScore.score_kind == "CHANNEL_OUTLIER"):
        assert s["expires_at"] == s["computed_at"] + timedelta(days=days)


def test_a_source_that_disappears_loses_the_scores_judged_from_its_metadata(disc):
    settings, engine, gaming, _ = disc
    set_role_model(engine, settings.configs_dir, "BULK_FILTER", "mock-chat", actor="cli", provider="mock")
    profile = make_profile(settings, engine, gaming)
    run_now(settings, engine, gaming, profile["id"])
    [judged, *_] = rows(engine, SourceScore, SourceScore.inputs_ref == "METADATA_ONLY")
    source_id = judged["source_id"]
    with write_transaction(engine) as conn:
        row = conn.execute(select(Source.__table__).where(Source.id == source_id)).one()
        sources.mark_unavailable(conn, row, now=datetime.now(UTC))
    left = rows(engine, SourceScore, SourceScore.source_id == source_id)
    assert left and "METADATA_ONLY" not in {s["inputs_ref"] for s in left}       # metric scores stay
    [gone] = rows(engine, Source, Source.id == source_id)
    assert gone["metadata_state"] == "UNAVAILABLE" and gone["title"] is None


def test_daily_schedule_starts_one_run_per_local_day(disc):
    settings, engine, gaming, _ = disc
    profile = make_profile(settings, engine, gaming, schedule="DAILY", schedule_time="09:00")
    early = datetime(2026, 10, 6, 3, 0, tzinfo=UTC)                  # 08:00 in Tashkent
    assert svc.due_scheduled_runs(engine, settings, early) == []
    late = datetime(2026, 10, 6, 5, 0, tzinfo=UTC)                   # 10:00 in Tashkent
    [run_id] = svc.due_scheduled_runs(engine, settings, late)
    executor_for(engine, settings, run_id).execute(run_id)
    assert svc.due_scheduled_runs(engine, settings, late + timedelta(hours=3)) == []
    [run] = rows(engine, DiscoveryRun, DiscoveryRun.id == run_id)
    assert (run["trigger"], run["requested_by"], run["profile_id"]) == ("SCHEDULED", "scheduler", profile["id"])


# -- profiles ------------------------------------------------------------------------------------


def test_profiles_are_validated_versioned_and_audited(disc):
    settings, engine, gaming, food = disc
    c = cfg(settings)
    p = make_profile(settings, engine, gaming)
    for bad in ({"queries": []}, {"queries": ["x"] * 11}, {"queries": ["a\x00b"]},
                {"queries": ["x"], "excluded_channel_ids": ["not-a-channel"]},
                {"queries": ["a", "b", "c"], "pages_per_query": 2, "daily_search_allocation": 5},
                {"queries": ["x"], "intent": "MOTION_REFERENCE"}, {"queries": ["x"], "pages_per_query": 5}):
        with pytest.raises(profiles.ProfileError):
            profiles.create_profile(engine, c, account_id=gaming.id, name="Bad", params=bad, actor="ui")
    updated = profiles.update_profile(engine, c, account_id=gaming.id, profile_id=p["id"], expected_version=1,
                                      actor="ui", params={**p["params"], "queries": ["gaming", "esports"]})
    assert updated["version"] == 2 and updated["params"]["queries"] == ["gaming", "esports"]
    with pytest.raises(profiles.ProfileError) as stale:
        profiles.update_profile(engine, c, account_id=gaming.id, profile_id=p["id"], expected_version=1,
                                actor="ui", name="Old form")
    assert stale.value.code == "VERSION_CONFLICT"
    with pytest.raises(profiles.ProfileError) as other:
        profiles.update_profile(engine, c, account_id=food.id, profile_id=p["id"], expected_version=2,
                                actor="ui", name="Not yours")
    assert other.value.status == 404
    actions = [r["action"] for r in rows(engine, AuditLog) if r["entity_type"] == "DISCOVERY_PROFILE"]
    assert actions == ["discovery.profile.create", "discovery.profile.update"]


def test_active_profiles_cannot_promise_more_search_calls_than_the_factory_has(disc):
    settings, engine, gaming, food = disc
    make_profile(settings, engine, gaming, daily_search_allocation=80)
    with pytest.raises(profiles.ProfileError) as exc:
        make_profile(settings, engine, food, daily_search_allocation=30)
    assert exc.value.code == "ALLOCATION_EXCEEDS_ALLOWANCE"
    make_profile(settings, engine, food, daily_search_allocation=20)


# -- retention -----------------------------------------------------------------------------------


def test_retention_purges_third_party_data_and_keeps_factory_records(disc):
    settings, engine, gaming, _ = disc
    set_role_model(engine, settings.configs_dir, "BULK_FILTER", "mock-chat", actor="cli", provider="mock")
    profile = make_profile(settings, engine, gaming)
    run_id, _ = run_now(settings, engine, gaming, profile["id"])
    c = cfg(settings)
    before = {t: count(engine, t) for t in (Source, DiscoveryEvent, DiscoveryRun, QuotaLedgerEntry, AICall)}
    assert retention.purge(engine, c, now=datetime.now(UTC))["snapshots"] == 0     # nothing due yet
    later = datetime.now(UTC) + timedelta(days=c.retention.days) - timedelta(hours=c.retention.purge_margin_hours)
    result = retention.purge(engine, c, now=later)
    assert result["snapshots"] > 0 and result["scores"] > 0 and result["source_metadata"] > 0
    assert count(engine, SourceMetricSnapshot) == 0 and count(engine, SourceScore) == 0
    for table, n in before.items():
        assert count(engine, table) == n, table                     # identity, events, runs, ledger, ai_calls kept
    for s in rows(engine, Source):
        assert s["metadata_state"] in ("PURGED", "UNAVAILABLE") and s["title"] is None
        assert s["provider_metadata"] is None and s["rights_evidence"] is None and s["rights_status"] == "UNKNOWN"
        assert s["external_id"] and s["canonical_url"].startswith("https://www.youtube.com/watch?v=")
    audit_rows = [r for r in rows(engine, AuditLog) if r["action"] == "discovery.retention.purge"]
    assert {r["actor"] for r in audit_rows} == {"policy:retention"} and len({r["detail"]["purge_id"]
                                                                              for r in audit_rows}) == 1
    for kind in ("scores", "snapshots", "source_metadata"):     # one row per changing batch, in its transaction
        assert sum(r["detail"].get(kind, 0) for r in audit_rows) == result[kind]
    assert retention.purge(engine, c, now=later)["snapshots"] == 0               # idempotent


# -- API ------------------------------------------------------------------------------------------


@pytest.fixture
def client(disc, tmp_path):
    settings, engine, gaming, food = disc
    settings = settings.model_copy(update={"disk_warning_gb": 0.0, "disk_critical_gb": 0.0})
    with TestClient(create_app(settings, ui_dir=tmp_path / "no-ui")) as c:
        yield c, settings, engine, gaming, food


def test_api_happy_path_profile_run_results(client):
    c, settings, engine, gaming, _ = client
    ov = c.get("/api/accounts/gaming/discovery").json()
    assert ov["youtube"]["credential"] == "FIXTURE" and ov["youtube"]["data_origin"] == "FIXTURE"
    assert ov["profiles"] == [] and ov["defaults"]["queries"] == ["Gaming"]
    assert ov["ai"]["state"] in ("NO_PROVIDER", "NO_CREDENTIAL", "PAID_AI_DISABLED")
    r = c.post("/api/accounts/gaming/discovery/profiles", headers=UI, json={"name": "Main", "params": ov["defaults"]})
    assert r.status_code == 201, r.text
    profile = r.json()
    r = c.post(f"/api/accounts/gaming/discovery/profiles/{profile['id']}/runs", headers=UI)
    assert r.status_code == 201 and r.json()["state"] == "QUEUED"
    run_id = r.json()["id"]
    executor_for(engine, settings, run_id).execute(run_id)
    detail = c.get(f"/api/accounts/gaming/discovery/runs/{run_id}").json()
    assert detail["run"]["state"] == "COMPLETED" and detail["run"]["quota"]["search_calls"] == 1
    kept = detail["results"]["kept"]
    assert kept and all(i["source"]["rights"]["status"] == "UNKNOWN" for i in kept)
    for item in kept:
        for comp in item["components"]:
            assert "value" not in comp and "inputs" not in comp           # Route A: no derived numbers shown
    assert detail["results"]["unavailable"][0]["source"]["metadata_state"] == "UNAVAILABLE"
    assert detail["results"]["filtered"][0]["event"]["filter_reason"] == "LIVE_OR_UPCOMING"
    first = kept[0]
    assert first["metrics"]["provider"] == "YOUTUBE" and first["metrics"]["observed_at"]
    assert first["source"]["thumbnail_url"].startswith("https://i.ytimg.com/")
    assert "https://i.ytimg.com" in c.get("/api/health").headers["content-security-policy"]


def test_api_is_scoped_to_the_account_in_the_url(client):
    c, settings, engine, gaming, food = client
    profile = make_profile(settings, engine, gaming)
    run_id, _ = run_now(settings, engine, gaming, profile["id"])
    assert c.get(f"/api/accounts/food/discovery/runs/{run_id}").status_code == 404
    r = c.post(f"/api/accounts/food/discovery/profiles/{profile['id']}/runs", headers=UI)
    assert r.status_code == 404 and r.json()["detail"]["code"] == "PROFILE_NOT_FOUND"
    assert c.get("/api/accounts/food/discovery").json()["runs"] == []
    assert c.get("/api/accounts/nope/discovery").status_code == 404
    assert c.get("/api/accounts/gaming/discovery/runs/not-a-ulid").status_code == 422


def test_api_errors_carry_a_code_and_never_provider_text(client, monkeypatch):
    c, settings, engine, gaming, _ = client
    profile = make_profile(settings, engine, gaming, queries=["bad key test"])
    run_id, _ = None, None
    r = c.post(f"/api/accounts/gaming/discovery/profiles/{profile['id']}/runs", headers=UI)
    run_id = r.json()["id"]
    with pytest.raises(runs.RunFailed):
        executor_for(engine, settings, run_id).execute(run_id)
    run = c.get(f"/api/accounts/gaming/discovery/runs/{run_id}").json()["run"]
    assert run["state"] == "FAILED" and run["error"]["code"] == "INVALID_CREDENTIAL"
    assert "keyInvalid" not in json.dumps(run)
    assert c.post(f"/api/accounts/gaming/discovery/profiles/{profile['id']}/runs").status_code == 403   # no CSRF
    bad = c.post("/api/accounts/gaming/discovery/profiles", headers=UI, json={"name": "x", "params": {}})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "INVALID_PARAMS"


def test_providers_report_paid_ai_and_youtube_without_secrets(client, monkeypatch):
    c, *_ = client
    monkeypatch.setenv("YOUTUBE_API_KEY", "AIza-DO-NOT-LEAK")
    monkeypatch.setenv("ANYMODEL_API_KEY", "sk-DO-NOT-LEAK")
    body = c.get("/api/providers").json()
    assert body["paid_ai"]["policy"]["enabled"] is False and body["paid_calls_enabled"] is False
    assert body["youtube"]["credential"] == "FIXTURE"
    assert "DO-NOT-LEAK" not in json.dumps(body)
    r = c.put("/api/providers/paid-ai", headers=UI, json={"enabled": True, "daily_cap_micros": 2_000_000,
                                                           "monthly_cap_micros": 20_000_000})
    assert r.status_code == 200 and r.json()["policy"]["enabled"] is True
    bad = c.put("/api/providers/paid-ai", headers=UI, json={"enabled": True, "daily_cap_micros": 5,
                                                             "monthly_cap_micros": 1})
    assert bad.status_code == 422
    r = c.put("/api/providers/roles/BULK_FILTER", headers=UI, json={"model": "mock-chat", "provider": "mock"})
    role = next(x for x in r.json()["roles"] if x["role"] == "BULK_FILTER")
    assert (role["provider"], role["model"]) == ("mock", "mock-chat")
    assert next(p for p in r.json()["providers"] if p["id"] == "mock")["available"] is True


def test_metadata_past_its_refresh_date_is_never_shown(client):
    c, settings, engine, gaming, _ = client
    profile = make_profile(settings, engine, gaming)
    run_id, _ = run_now(settings, engine, gaming, profile["id"])
    with write_transaction(engine) as conn:              # the purge has not run (factory stopped, kill switch)
        conn.execute(Source.__table__.update().where(Source.metadata_state == "AVAILABLE").values(
            refresh_due_at=datetime.now(UTC) - timedelta(minutes=1)))
    kept = c.get(f"/api/accounts/gaming/discovery/runs/{run_id}").json()["results"]["kept"]
    assert kept and {i["source"]["metadata_state"] for i in kept} == {"PURGED"}
    for item in kept:
        assert item["source"]["title"] is None and item["source"]["thumbnail_url"] is None
        assert item["source"]["rights"]["evidence"] is None


def test_profile_defaults_survive_account_settings_a_profile_would_reject(client):
    c, *_ = client
    r = c.put("/api/accounts/gaming/discovery", headers=UI,
              json={"negative_keywords": ["x" * 70, "spoiler"]})     # the account allows 80, a profile 60
    assert r.status_code == 200, r.text
    defaults = c.get("/api/accounts/gaming/discovery").json()["defaults"]
    assert defaults is not None and defaults["negative_keywords"] == ["spoiler"]
    assert defaults["queries"] == ["Gaming"]


def test_a_paid_model_without_a_price_is_reported_as_no_price(disc, monkeypatch):
    settings, engine, *_ = disc
    monkeypatch.setenv("ANYMODEL_API_KEY", "sk-test-not-real")
    assert svc.ai_ranking_status(engine, settings)["state"] == "PAID_AI_DISABLED"
    budget.set_paid_ai(engine, enabled=True, daily_cap_micros=2_000_000, monthly_cap_micros=20_000_000,
                       actor="cli", time_zone="Asia/Tashkent")
    status = svc.ai_ranking_status(engine, settings)
    assert (status["state"], status["provider"], status["paid"]) == ("NO_PRICE", "anymodel", True)


def test_ai_status_stops_where_the_runner_stops_and_never_reports_a_fallback_it_cannot_reach(disc, monkeypatch,
                                                                                               tmp_path):
    settings, engine, *_ = disc
    configs = tmp_path / "configs"
    shutil.copytree(settings.configs_dir, configs)
    routing = configs / "ai_routing.toml"
    routing.write_text(routing.read_text(encoding="utf-8").replace(
        "[fallbacks]\n", '[fallbacks]\nBULK_FILTER = [{ provider = "mock", model = "mock-chat" }]\n'),
        encoding="utf-8")
    settings = settings.model_copy(update={"configs_dir": configs})
    monkeypatch.setenv("ANYMODEL_API_KEY", "sk-test-not-real")
    # The paid primary is refused by the budget, and ChatRunner does not fall back after a budget refusal.
    assert svc.ai_ranking_status(engine, settings)["state"] == "PAID_AI_DISABLED"
    budget.set_paid_ai(engine, enabled=True, daily_cap_micros=2_000_000, monthly_cap_micros=20_000_000,
                       actor="cli", time_zone="Asia/Tashkent")
    assert svc.ai_ranking_status(engine, settings)["state"] == "NO_PRICE"
    monkeypatch.delenv("ANYMODEL_API_KEY")
    status = svc.ai_ranking_status(engine, settings)             # no key: skipped, so the mock fallback runs
    assert (status["state"], status["provider"]) == ("READY", "mock")


def test_ai_status_says_when_the_paid_cap_is_used_up(disc, monkeypatch, tmp_path):
    settings, engine, gaming, _ = disc
    configs = tmp_path / "configs"
    shutil.copytree(settings.configs_dir, configs)
    routing = configs / "ai_routing.toml"
    routing.write_text(routing.read_text(encoding="utf-8").replace(
        '[catalog.anymodel."ds/deepseek-v4-flash"]\n',
        '[catalog.anymodel."ds/deepseek-v4-flash"]\ninput_price_micros_per_mtok = 100000\n'
        'output_price_micros_per_mtok = 200000\nprice_currency = "USD"\nprice_source = "test"\n'), encoding="utf-8")
    settings = settings.model_copy(update={"configs_dir": configs})
    monkeypatch.setenv("ANYMODEL_API_KEY", "sk-test-not-real")
    budget.set_paid_ai(engine, enabled=True, daily_cap_micros=1000, monthly_cap_micros=1000, actor="cli",
                       time_zone="Asia/Tashkent")
    assert svc.ai_ranking_status(engine, settings)["state"] == "READY"
    with write_transaction(engine) as conn:
        conn.execute(AICall.__table__.insert().values(
            id=new_ulid(), provider="anymodel", model="ds/deepseek-v4-flash", role="BULK_FILTER",
            owner_scope="GLOBAL", global_reason="test", route_position=0, state="OUTCOME_UNKNOWN", success=False,
            estimated_cost_micros=1000, estimated_cost_currency="USD", created_at=datetime.now(UTC)))
    assert svc.ai_ranking_status(engine, settings)["state"] == "CAP_REACHED"


def test_the_discovery_worker_runs_a_job_end_to_end(disc):
    """Through the real queue + handler path (no subprocess): lease, run, complete."""
    settings, engine, gaming, _ = disc
    from factory.backend.jobs.queue import JobQueue
    from factory.backend.workers.context import JobContext
    from factory.backend.workers.handlers import load_handlers

    profile = make_profile(settings, engine, gaming)
    run = svc.start_run(engine, settings, gaming, profile["id"], actor="ui")
    queue = JobQueue(engine)
    lease = queue.lease("W" * 26, "NET")
    queue.start(lease)
    ctx = JobContext(lease, settings, engine, "W" * 26, identity=None)          # type: ignore[arg-type]
    result = load_handlers()["discovery.run"](ctx)
    queue.complete(lease, result)
    assert result == {"run_id": run["id"], "state": "COMPLETED"}
    assert rows(engine, Job)[0]["state"] == "COMPLETED"
    assert rows(engine, DiscoveryRun)[0]["attempts"] == 1


def test_fixture_dataset_is_fake_and_has_no_secrets():
    text = FIXTURE.read_text(encoding="utf-8")
    assert "AIza" not in text and "Not real videos" in text
    assert isinstance(Path(FIXTURE), Path)


# -- migration 0005 ---------------------------------------------------------------------


def test_upgrade_from_0004_keeps_ai_calls_as_global_and_downgrade_round_trips(settings):
    from alembic import command
    from sqlalchemy import inspect, text

    from factory.backend.database.migrate import alembic_config, current_revision, head_revision, upgrade

    settings.ensure_dirs()
    cfg = alembic_config(settings.db_url)
    command.upgrade(cfg, "0004")
    engine = make_engine(settings.db_url)
    phase5 = {"discovery_profiles", "discovery_runs", "discovery_events", "sources", "source_metric_snapshots",
              "source_scores", "quota_ledger"}
    try:
        with engine.begin() as conn:
            for call_id, ok, micros in (("A" * 26, 1, 2_000), ("B" * 26, 0, None)):
                conn.execute(text(
                    "INSERT INTO ai_calls (id, provider, model, role, success, created_at, estimated_cost_micros,"
                    " estimated_cost_currency) VALUES (:id, 'anymodel', 'ds/deepseek-v4-flash', 'BULK_FILTER', :ok,"
                    " :at, :m, :c)"), {"id": call_id, "ok": ok, "at": NOW.replace(tzinfo=None), "m": micros,
                                       "c": None if micros is None else "USD"})
        upgrade(settings.db_url)
        assert current_revision(settings.db_url) == head_revision(settings.db_url)   # 0005 and later
        assert phase5 <= set(inspect(engine).get_table_names())
        with engine.connect() as conn:
            got = conn.execute(text("SELECT id, owner_scope, global_reason, state, discovery_run_id,"
                                    " estimated_cost_micros FROM ai_calls ORDER BY id")).all()
        assert [tuple(r) for r in got] == [
            ("A" * 26, "GLOBAL", "recorded before Phase 5", "SUCCESS", None, 2_000),
            ("B" * 26, "GLOBAL", "recorded before Phase 5", "DEFINITE_FAILURE", None, None),
        ]

        command.downgrade(cfg, "0004")
        engine.dispose()
        assert current_revision(settings.db_url) == "0004"
        assert not phase5 & set(inspect(engine).get_table_names())
        with engine.connect() as conn:
            cols = {r.name for r in conn.execute(text("PRAGMA table_info(ai_calls)"))}
            kept = conn.execute(text("SELECT id, estimated_cost_micros FROM ai_calls ORDER BY id")).all()
        assert "owner_scope" not in cols and [tuple(r) for r in kept] == [("A" * 26, 2_000), ("B" * 26, None)]
        upgrade(settings.db_url)
        assert current_revision(settings.db_url) == head_revision(settings.db_url)
    finally:
        engine.dispose()


# -- P5-FENCE: a worker whose job lease was reclaimed writes nothing ---------------------------------


def _started_run(settings, engine, gaming, **params):
    profile = make_profile(settings, engine, gaming, **params)
    return svc.start_run(engine, settings, gaming, profile["id"], actor="ui"), profile


def test_a_stale_worker_cannot_book_quota(disc):
    from tests.helpers import take_over_job

    settings, engine, gaming, _ = disc
    run, profile = _started_run(settings, engine, gaming)
    stale = hold_run_job(engine, run["id"])
    take_over_job(engine)
    guard = QuotaGuard(engine, cfg(settings), "FIXTURE", run_id=run["id"], profile_id=profile["id"],
                       account_id=gaming.id, search_allocation=10, lease_token=stale)
    with pytest.raises(RunStopped), guard.request("search.list"):
        pytest.fail("a stale worker must not send")
    assert count(engine, QuotaLedgerEntry) == 0
    with pytest.raises(ValueError):                    # there is no unfenced mode
        QuotaGuard(engine, cfg(settings), "FIXTURE", run_id=run["id"])
    with pytest.raises(ValueError):
        runs.Executor(engine, settings, lease_token="")
    with pytest.raises(TypeError):
        runs.Executor(engine, settings)                # type: ignore[call-arg]


def test_a_stale_executor_writes_nothing_and_the_current_attempt_completes(disc):
    from tests.helpers import take_over_job

    settings, engine, gaming, _ = disc
    set_role_model(engine, settings.configs_dir, "BULK_FILTER", "mock-chat", actor="cli", provider="mock")
    run, _profile = _started_run(settings, engine, gaming)
    stale = executor_for(engine, settings, run["id"])
    started = stale._begin(run["id"])                  # attempt 1 starts, then its worker hangs and loses the lease
    assert started.state == "RUNNING"
    new = take_over_job(engine)
    current = runs.Executor(engine, settings, job_id=new.job_id, attempt=new.attempt, lease_token=new.token)
    assert current._begin(run["id"]) is not None
    version = rows(engine, DiscoveryRun, DiscoveryRun.id == run["id"])[0]["version"]

    fetched = runs.Fetched([], {}, {}, 0, [])
    with pytest.raises(runs.RunGone):
        stale._write_results(started, fetched)
    with pytest.raises(runs.RunGone):
        stale._save_checkpoint(run["id"], runs.SearchProgress())
    with pytest.raises(runs.RunGone):
        stale._store_ai(run["id"], {})
    with pytest.raises(runs.RunGone):
        stale._finish(run["id"], {"reason": None, "total": 0})
    stale._update(run["id"], state="RUNNING", warning=runs._warning("RETRYING", attempt=1, reason="X"))
    stale.fail(run["id"], "INTERNAL_ERROR", "stale")
    assert stale.execute(run["id"]) == {"run_id": run["id"], "skipped": True}
    [row] = rows(engine, DiscoveryRun, DiscoveryRun.id == run["id"])
    assert (row["state"], row["version"], row["error_code"], row["warnings"]) == ("RUNNING", version, None, [])
    assert count(engine, Source) == count(engine, SourceScore) == count(engine, AICall) == 0
    assert count(engine, QuotaLedgerEntry) == 0

    assert current.execute(run["id"]) == {"run_id": run["id"], "state": "COMPLETED"}      # the owner finishes the run
    [done] = rows(engine, DiscoveryRun, DiscoveryRun.id == run["id"])
    assert done["state"] == "COMPLETED" and done["ranking"]["ai_state"] == "COMPLETED"
    assert count(engine, Source) > 0 and count(engine, AICall) == 1


def test_a_run_is_not_started_by_a_worker_that_does_not_hold_its_job(disc):
    from tests.helpers import take_over_job

    settings, engine, gaming, _ = disc
    run, _profile = _started_run(settings, engine, gaming)
    stale = hold_run_job(engine, run["id"])
    take_over_job(engine)
    assert runs.Executor(engine, settings, lease_token=stale).execute(run["id"]) == {"run_id": run["id"],
                                                                                    "skipped": True}
    [row] = rows(engine, DiscoveryRun, DiscoveryRun.id == run["id"])
    assert row["state"] == "QUEUED" and row["attempts"] == 0 and count(engine, QuotaLedgerEntry) == 0


def test_a_takeover_while_the_ai_request_is_out_never_sends_the_batch_twice(disc, monkeypatch):
    """Review scenario: attempt A's request is out when its lease is reclaimed and attempt B runs the whole run."""
    from tests.helpers import take_over_job

    settings, engine, gaming, _ = disc
    set_role_model(engine, settings.configs_dir, "BULK_FILTER", "mock-chat", actor="cli", provider="mock")
    run, _profile = _started_run(settings, engine, gaming)
    token_a = hold_run_job(engine, run["id"])
    sent: list[str] = []
    original = MockAIProvider.complete
    nested: dict[str, object] = {}

    def complete(self, model_id, request, *, structured_output=False):
        sent.append(model_id)
        if len(sent) == 1:                              # A's request is out: its lease is reclaimed, B runs the run
            new = take_over_job(engine)
            nested["result"] = runs.Executor(engine, settings, job_id=new.job_id, attempt=2,
                                             lease_token=new.token).execute(run["id"])
        return original(self, model_id, request, structured_output=structured_output)

    monkeypatch.setattr(MockAIProvider, "complete", complete)
    result = runs.Executor(engine, settings, job_id=None, attempt=1, lease_token=token_a).execute(run["id"])
    assert result == {"run_id": run["id"], "skipped": True}           # A was fenced when it tried to store its answer
    assert nested["result"] == {"run_id": run["id"], "state": "COMPLETED"}
    assert len(sent) == 1                                              # B did not send the batch again
    sendable = ("SUBMITTING", "SUCCESS", "OUTCOME_UNKNOWN")
    per_subject: dict[str, int] = {}
    for call in rows(engine, AICall):
        if call["state"] in sendable:
            per_subject[call["subject_key"]] = per_subject.get(call["subject_key"], 0) + 1
    assert per_subject and max(per_subject.values()) == 1
    [done] = rows(engine, DiscoveryRun, DiscoveryRun.id == run["id"])
    assert done["state"] == "COMPLETED" and done["ranking"]["ai_reason"] == "AI_NOT_REPEATED"
    ai = rows(engine, SourceScore, SourceScore.run_id == run["id"], SourceScore.score_kind == "NICHE_RELEVANCE")
    assert ai and {s["status"] for s in ai} == {"NOT_COMPUTED"}
    assert {s["reasons"][0]["code"] for s in ai} == {"AI_NOT_REPEATED"}


def test_an_unknown_outcome_with_a_new_attempt_marks_the_subject_not_repeated(disc, monkeypatch):
    from factory.backend.ai.contract import CallOutcome, FailureKind, ProviderCallError
    from tests.helpers import take_over_job

    settings, engine, gaming, _ = disc
    set_role_model(engine, settings.configs_dir, "BULK_FILTER", "mock-chat", actor="cli", provider="mock")
    run, _profile = _started_run(settings, engine, gaming)
    token_a = hold_run_job(engine, run["id"])
    sent: list[str] = []
    taken: dict[str, object] = {}

    def times_out_after_the_takeover(self, model_id, request, *, structured_output=False):
        sent.append(model_id)
        taken["lease"] = take_over_job(engine)         # A's lease is reclaimed while its request is out
        raise ProviderCallError(CallOutcome.OUTCOME_UNKNOWN, FailureKind.TIMEOUT, "mock: no answer in time")

    monkeypatch.setattr(MockAIProvider, "complete", times_out_after_the_takeover)
    stale = runs.Executor(engine, settings, attempt=1, lease_token=token_a).execute(run["id"])
    assert stale == {"run_id": run["id"], "skipped": True}             # A is fenced; its outcome was still recorded
    [call] = rows(engine, AICall)
    assert call["state"] == "OUTCOME_UNKNOWN" and call["error_class"] == "TIMEOUT" and len(sent) == 1
    new = taken["lease"]
    done = runs.Executor(engine, settings, attempt=2, lease_token=new.token).execute(run["id"])
    assert done == {"run_id": run["id"], "state": "COMPLETED"} and len(sent) == 1       # no retry, no fallback
    ai = rows(engine, SourceScore, SourceScore.run_id == run["id"], SourceScore.score_kind == "NICHE_RELEVANCE")
    assert ai and {s["status"] for s in ai} == {"NOT_COMPUTED"}
    assert {s["reasons"][0]["code"] for s in ai} == {"AI_NOT_REPEATED"}


@pytest.mark.parametrize("outcome,refusal", [("OK", "FACTORY_ALLOWANCE_EXHAUSTED"),
                                             ("QUOTA_EXCEEDED", "PROVIDER_QUOTA_EXHAUSTED")])
def test_upload_quota_is_enforced_without_blocking_discovery(disc, outcome, refusal):
    settings, engine, gaming, _ = disc
    c = cfg(settings)
    upload = c.buckets["VIDEO_UPLOADS"].model_copy(update={"factory_allowance_per_day": 1})
    c = c.model_copy(update={"buckets": {**c.buckets, "VIDEO_UPLOADS": upload}})
    now = datetime.now(UTC)
    guard = QuotaGuard(engine, c, "FIXTURE", account_id=gaming.id, clock=lambda: now)
    with guard.request("videos.insert") as ticket:
        ticket.settle(outcome, http_status=200 if outcome == "OK" else 403)
    with pytest.raises(QuotaRefused) as exc, guard.request("videos.insert"):
        pytest.fail("an exhausted upload bucket admitted a second request")
    assert exc.value.code == refusal
    with engine.connect() as conn:
        buckets = bucket_status(conn, c, now)["buckets"]
        assert buckets["VIDEO_UPLOADS"]["used"] == 1
        assert buckets["DEFAULT"]["used"] == buckets["SEARCH"]["used"] == 0
        assert search_calls_left(conn, c, now, "P" * 26, 3) == (3, None)
    with guard.request("channels.list") as read:
        read.settle("OK", http_status=200)


def test_the_committed_quota_facts_match_the_verified_google_model():
    """Quota schedule verified against the Google references in configs/youtube.toml."""
    c = youtube_config(PROJECT_ROOT / "configs")
    assert (c.buckets["SEARCH"].unit, c.buckets["SEARCH"].google_default_per_day) == ("calls", 100)
    assert (c.buckets["DEFAULT"].unit, c.buckets["DEFAULT"].google_default_per_day) == ("units", 10000)
    assert (c.buckets["VIDEO_UPLOADS"].unit, c.buckets["VIDEO_UPLOADS"].google_default_per_day) == ("calls", 100)
    assert all(b.factory_allowance_per_day <= b.google_default_per_day for b in c.buckets.values())
    assert (c.operations["search.list"].bucket, c.operations["search.list"].units) == ("SEARCH", 1)
    assert (c.operations["videos.insert"].bucket, c.operations["videos.insert"].units) == ("VIDEO_UPLOADS", 1)
    for name in ("videos.list", "channels.list", "playlistItems.list"):
        assert (c.operations[name].bucket, c.operations[name].units) == ("DEFAULT", 1)
    assert c.api.quota_time_zone == "America/Los_Angeles"
    # The ledger version changes with the quota model, independently of documentation rechecks.
    assert c.api.facts_version == "youtube-quota-2026-11-23"
    checked, sources = c.api.facts_checked.split(": ", 1)
    verified = date.fromisoformat(checked)
    assert checked == verified.isoformat() and verified >= date(2026, 12, 14)
    assert sources == (
        "https://developers.google.com/youtube/data/determine_quota_cost and "
        "https://developers.google.com/youtube/data/reference/rest/v3/videos/insert"
    )
    assert {"resumable.status", "resumable.chunk"}.isdisjoint(c.operations)


# -- P5-SCORE-UNIQ ------------------------------------------------------------------------------------


def test_one_score_of_a_kind_per_source_and_run_and_the_schema_has_no_drift(disc):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from alembic.script import ScriptDirectory
    from sqlalchemy import inspect
    from sqlalchemy.exc import IntegrityError

    from factory.backend.database.base import Base
    from factory.backend.database.migrate import alembic_config

    settings, engine, gaming, _ = disc
    run_id, _result = run_now(settings, engine, gaming, make_profile(settings, engine, gaming)["id"])
    first = rows(engine, SourceScore, SourceScore.run_id == run_id)[0]
    source_id, kind = first["source_id"], first["score_kind"]
    before = count(engine, SourceScore)
    with pytest.raises(IntegrityError):
        with write_transaction(engine) as conn:
            runs._insert_score(conn, Component(kind, "INSUFFICIENT_DATA", "none", "METRICS"),
                               source_id=source_id, account_id=None, run_id=run_id, now=NOW,
                               expires_at=NOW + timedelta(days=1), version="x")
    assert count(engine, SourceScore) == before
    with engine.connect() as conn:
        uniques = {u["name"]: u["column_names"] for u in inspect(conn).get_unique_constraints("source_scores")}
        indexes = {i["name"] for i in inspect(conn).get_indexes("source_scores")}
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
    assert uniques == {"uq_source_scores_run_source_kind": ["run_id", "source_id", "score_kind"]}
    assert "ix_source_scores_run_source" not in indexes
    assert diff == []                                    # the models and the migrations agree
    assert len(ScriptDirectory.from_config(alembic_config(settings.db_url)).get_heads()) == 1


def test_a_retry_after_stored_ai_batches_adds_no_duplicate_scores(disc, monkeypatch):
    settings, engine, gaming, _ = disc
    set_role_model(engine, settings.configs_dir, "BULK_FILTER", "mock-chat", actor="cli", provider="mock")
    run = svc.start_run(engine, settings, gaming, make_profile(settings, engine, gaming)["id"], actor="ui")

    class Stop(Exception):
        pass

    original = runs.Executor._finish
    monkeypatch.setattr(runs.Executor, "_finish", lambda self, run_id, outcome: (_ for _ in ()).throw(Stop()))
    with pytest.raises(Stop):
        executor_for(engine, settings, run["id"]).execute(run["id"])
    stored = count(engine, SourceScore)
    monkeypatch.setattr(runs.Executor, "_finish", original)
    executor_for(engine, settings, run["id"], attempt=2).execute(run["id"])
    assert count(engine, SourceScore) == stored
    keys = [(s["source_id"], s["score_kind"]) for s in rows(engine, SourceScore, SourceScore.run_id == run["id"])]
    assert len(keys) == len(set(keys))


def test_one_broken_profile_does_not_stop_the_other_scheduled_runs(disc, monkeypatch):
    settings, engine, gaming, food = disc
    broken = make_profile(settings, engine, gaming, schedule="DAILY", schedule_time="09:00")
    good = make_profile(settings, engine, food, schedule="DAILY", schedule_time="09:00")
    with write_transaction(engine) as conn:                       # a value the API would refuse, as if saved by hand
        conn.execute(DiscoveryProfile.__table__.update().where(DiscoveryProfile.__table__.c.id == broken["id"]).values(
            params={**broken["params"], "schedule_time": "not-a-time"}))
    logged = []
    monkeypatch.setattr(svc.log, "warning", lambda event, **fields: logged.append((event, fields)))
    late = datetime(2026, 10, 6, 5, 0, tzinfo=UTC)
    started = svc.due_scheduled_runs(engine, settings, late)
    assert [r["profile_id"] for r in rows(engine, DiscoveryRun, DiscoveryRun.id.in_(started))] == [good["id"]]
    assert logged == [("discovery.scheduled_run.error", {"profile": broken["id"], "error": "ValueError"})]
    assert "not-a-time" not in str(logged)                          # the type only, never the message
