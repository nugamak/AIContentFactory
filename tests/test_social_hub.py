"""Wave A acceptance with a real 15s master, isolated SQLite and mock-only provider calls."""
import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from tests.loopback_client import TestClient
from sqlalchemy import select, update

from factory.backend.api.app import create_app
from factory.backend.core.ids import utcnow
from factory.backend.database.base import make_engine, make_session_factory, write_transaction
from factory.backend.database.migrate import alembic_config, upgrade
from factory.backend.database.models import Account, Job
from factory.backend.jobs import social_journal
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.states import InvalidTransition, ResourceClass
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review.service import ReviewError
from factory.backend.services import social_hub as hub
from factory.backend.services import social_providers as providers
from factory.backend.services.config_service import resolve_for_account, seed_from_files
from factory.backend.settings import PROJECT_ROOT, Settings
from factory.backend.workers.runner import Worker
from master_helpers import UI, file_of, flip
from social_hub_helpers import make_social_master


def backup_database(source, target):
    with closing(sqlite3.connect(source)) as origin, closing(sqlite3.connect(target)) as dest:
        origin.backup(dest)


@pytest.fixture(scope="module")
def baseline(tmp_path_factory):
    root = tmp_path_factory.mktemp("social-fixture")
    configs = root / "configs"
    shutil.copytree(PROJECT_ROOT / "configs", configs)
    template = (configs / "accounts/gaming.toml").read_text(encoding="utf-8")
    for i in range(8):
        (configs / f"accounts/demo{i}.toml").write_text(template.replace('slug = "gaming"', f'slug = "demo{i}"'),
                                                        encoding="utf-8")
    settings = Settings(data_dir=root / "data", configs_dir=configs)
    settings.ensure_dirs()
    upgrade(settings.db_url, settings.db_path, settings.backups_dir)
    engine = make_engine(settings.db_url)
    try:
        with make_session_factory(engine).begin() as session:
            seed_from_files(session, configs)
        with engine.connect() as conn:
            accounts = dict(conn.execute(select(Account.slug, Account.id)).all())
        assert len(accounts) == 10
        s2, item, version, artifact, decision = make_social_master(settings, engine, accounts["gaming"], root / "media")
        master = {"item_id": item["id"], "edit_id": version["id"], "artifact_id": artifact["id"],
                  "decision_id": decision["id"], "sha256": artifact["sha256"], "rights_version": 1}
        return settings, accounts, master, artifact, s2.source_id
    finally:
        engine.dispose()


@pytest.fixture
def env(tmp_path, baseline, monkeypatch):
    original, accounts, master, artifact, source_id = baseline
    settings = original.model_copy(update={"data_dir": tmp_path / "data"})
    settings.ensure_dirs()
    backup_database(original.db_path, settings.db_path)
    shutil.copytree(original.media_dir, settings.media_dir, dirs_exist_ok=True)
    engine = make_engine(settings.db_url)
    now = utcnow()
    monkeypatch.setattr(hub, "utcnow", lambda: now)
    monkeypatch.setattr(social_journal, "utcnow", lambda: now)
    with make_session_factory(engine)() as session:
        zone = resolve_for_account(session, "gaming")[1].config.account.timezone
    try:
        yield SimpleNamespace(settings=settings, engine=engine, accounts=accounts, account=accounts["gaming"],
                              paths=MediaPaths(settings.media_dir), master=master, artifact=artifact, source_id=source_id,
                              now=now, timezone=zone)
    finally:
        engine.dispose()


def destination(env, suffix="1", *, platform="X"):
    spec = providers.CATALOG[platform]
    external = suffix if platform == "X" else spec["external_id_example"]
    return hub.link(env.engine, env.account, {"platform": platform, "external_id": external, "label": f"Fixture {suffix}",
                                            "scopes": spec["required_scopes"]})


def body(env, *targets, timezone=None, local_time=None):
    timezone = timezone or env.timezone
    wall = local_time or env.now.astimezone(ZoneInfo(timezone)).strftime("%Y-%m-%dT%H:%M")
    return {"request_id": str(uuid4()), "master": env.master, "timezone": timezone, "local_time": wall,
            "targets": [{"connection_id": d["id"], "version": d["version"], "text": f"Owned clip / ролик {i}"}
                        for i, d in enumerate(targets)]}


def schedule(env, obj):
    return hub.schedule(env.engine, env.paths, env.account, obj, obj["timezone"])["jobs"]


def run_job(env, job, adapter=None):
    return hub.run_now(env.engine, env.paths, env.account, job, adapter=adapter)


def actor_overview(env):
    return hub.overview(env.engine, env.account, "UTC")


def test_autopilot_shows_only_reviewable_clips_and_active_account_schedules(env):
    from factory.backend.database.models import ContentItem, DiscoveryProfile
    from factory.backend.services.social_daily_tables import profiles

    with write_transaction(env.engine) as conn:
        for slug, status in (("gaming", "ACTIVE"), ("gaming", "PAUSED"), ("food", "ACTIVE")):
            conn.execute(DiscoveryProfile.__table__.insert().values(
                account_id=env.accounts[slug], name=slug + status, intent="CLIP_SOURCE", provider="YOUTUBE",
                status=status, params={"schedule": "DAILY", "schedule_time": "12:30"}))
        conn.execute(profiles.insert().values(
            account_id=env.account, version=1, plan_id="fixture", plan_version=3, timezone=env.timezone,
            local_time="10:15", enabled=True, topics=["fixture"], automation={"mode": "fixture"}))
        clips = conn.execute(select(ContentItem.id, ContentItem.pipeline_run_id).where(
            ContentItem.account_id == env.account, ContentItem.review_state == "NEW")).all()
        assert len(clips) == 2
        conn.execute(update(ContentItem).where(ContentItem.id == clips[0].id).values(preview_state="FAILED"))

    with TestClient(create_app(env.settings)) as api:
        result = api.get("/api/accounts/gaming/social/autopilot").json()
        assert result["review"] == {"count": 1, "run": clips[1].pipeline_run_id, "item": clips[1].id}
        assert result["searches"] == [{"name": "gamingACTIVE", "time": "12:30"}]
        assert result["daily"]["plan_version"] == 3 and result["daily"]["automatic"]
        assert api.get("/api/accounts/food/social/autopilot").json()["daily"] is None


def test_autopilot_leases_only_due_mock_jobs_and_respects_pause_and_scope(env, tmp_path):
    from factory.backend.jobs.control import set_kill_switch
    from factory.backend.jobs.queue import JobSpec
    from factory.desktop import autopilot_settings

    settings = autopilot_settings(tmp_path, discovery=False, cycle_sha=None, social_mock=True)
    settings = settings.model_copy(update={"data_dir": env.settings.data_dir, "configs_dir": env.settings.configs_dir})
    queue = JobQueue(env.engine)
    foreign = [queue.enqueue(JobSpec(stage, ResourceClass.PUB, {"test": stage}, account_id=env.account)).job_id
               for stage in ("s3.youtube.upload", "s3.x.publish", "future.platform")]
    later = (env.now + timedelta(days=1)).astimezone(ZoneInfo(env.timezone)).strftime("%Y-%m-%dT%H:%M")
    future, = schedule(env, body(env, destination(env, "100"), local_time=later))
    due, = schedule(env, body(env, destination(env, "101")))
    root = "/api/accounts/gaming/social/autopilot"

    def run():
        assert Worker(settings, env.engine, ResourceClass.PUB, max_jobs=1, idle_exit_s=0).run() == 0

    with TestClient(create_app(settings, ui_dir=tmp_path / "none")) as client:
        before = client.get(root).json()
        assert before["session"]["simulation"] and not before["session"]["discovery"]
        assert before["social"]["waiting"] == 2 and before["social"]["destinations"] == 2
        other = client.get(root.replace("gaming", "food")).json()
        assert not other["social"]["waiting"] and not other["social"]["destinations"]
        assert other["review"]["item"] is None
        set_kill_switch(env.engine, True, actor="test")
        assert client.get(root).json()["session"]["paused"]
        run()
        assert client.get(root).json()["social"]["confirmed"] == 0
        set_kill_switch(env.engine, False, actor="test")
        run()
        run()  # A fresh worker cannot redeliver the completed take.
        after = client.get(root).json()
        assert after["social"]["waiting"] == after["social"]["confirmed"] == 1
        assert after["social"]["next"] > before["social"]["next"]
    with env.engine.connect() as conn:
        assert conn.scalar(select(Job.attempts).where(Job.id == due)) == 1
        assert all(n == 0 for n in conn.scalars(select(Job.attempts).where(Job.id.in_([*foreign, future]))))


def test_ten_accounts_real_routes_and_same_platform_destinations(env, tmp_path):
    with TestClient(create_app(env.settings, ui_dir=tmp_path / "none")) as client:
        make_link = {"platform": "X", "external_id": "301", "label": "Original", "scopes": providers.CATALOG["X"]["required_scopes"]}
        for i, slug in enumerate(env.accounts):
            url = f"/api/accounts/{slug}/social"
            assert client.put(url + "/connections", json=make_link).status_code == 403
            created = client.put(url + "/connections", headers=UI, json=make_link | {"label": f"dest-{slug}"})
            assert created.status_code == 200, created.text
            listed = client.get(url).json()
            assert [link["label"] for link in listed["connections"]] == [f"dest-{slug}"]
            assert listed["mode"] == "MOCK" and listed["jobs"] == []
            assert bool(listed["masters"]) == (slug == "gaming")
        prefix = "/api/accounts/gaming/social"
        listing = client.get(prefix).json()
        first = listing["connections"][0]
        second = client.put(prefix + "/connections", headers=UI, json=make_link | {"external_id": "302"}).json()
        assert first["id"] != second["id"]
        assert next(m for m in listing["masters"] if m["artifact_id"] == env.master["artifact_id"])["duration_us"] == 15_000_000
        # Use an unambiguous future wall time, then check routing and isolation, without dispatching early.
        plan = body(env, first, second, timezone=listing["timezone"], local_time="2035-01-01T15:00")
        res = client.post(prefix + "/plans", headers=UI, json=plan)
        assert res.status_code == 200, res.text
        jobs = res.json()["jobs"]
        assert len(set(jobs)) == 2 and [j["id"] for j in client.get(prefix).json()["jobs"]] != []
        assert client.post(prefix + "/plans", headers=UI, json=plan).json() == {"jobs": jobs}
        altered = plan | {"local_time": "2035-01-02T15:00"}
        assert client.post(prefix + "/plans", headers=UI, json=altered).status_code == 409
        elsewhere = "/api/accounts/food/social"
        assert client.get(elsewhere).json()["jobs"] == []
        for verb in ("simulate", "cancel"):
            assert client.post(elsewhere + f"/jobs/{jobs[0]}/{verb}", headers=UI, json={}).status_code == 404
        assert client.post(elsewhere + f"/connections/{first['id']}/revoke", headers=UI,
                           json={"expected_version": 1}).status_code == 404
        assert client.post(prefix + f"/jobs/{jobs[0]}/simulate", headers=UI, json={}).json()["state"] == "QUEUED"
        assert client.post(prefix + f"/jobs/{jobs[0]}/cancel", headers=UI, json={}).json()["state"] == "CANCELLED"
        assert client.post(prefix + f"/jobs/{jobs[1]}/simulate", headers=UI, json={"token": "fixture"}).status_code == 422


def test_concurrent_plan_replays_unique_original_and_rolls_back_partial_batch(env):
    first, second = destination(env), destination(env, "2")
    original = body(env, first)
    with ThreadPoolExecutor(max_workers=2) as workers:
        futures = [workers.submit(schedule, env, original) for _ in range(2)]
        assert (one := futures[0].result(timeout=15)) == futures[1].result(timeout=15)
    with pytest.raises(ReviewError) as clash:
        schedule(env, body(env, second, first))
    assert clash.value.code == "SOCIAL_DESTINATION_ALREADY_RESERVED"
    assert [j["id"] for j in actor_overview(env)["jobs"]] == one
    # Second target's tentative reservation is rolled back with the transaction.
    assert len(schedule(env, body(env, second))) == 1


def test_each_platform_yields_only_bound_mock_receipt_and_zero_cost(env):
    targets = [destination(env, str(i + 10), platform=k) for i, k in enumerate(providers.CATALOG)]
    jobs = schedule(env, body(env, *targets))
    assert len(jobs) == len(targets)
    for job, target in zip(jobs, targets, strict=True):
        done = run_job(env, job)
        assert (done["state"], done["platform"], done["external_id"]) == ("COMPLETED", target["platform"], target["external_id"])
        assert done["post_id"].startswith(f"mock:{target['platform']}:") and done["cost_usd"] == "0"
        assert [e["kind"] for e in done["events"]] == ["SCHEDULED", "SUBMITTING", "CONFIRMED"]
        assert run_job(env, job) == done


def test_existing_pub_worker_delivers_due_mock_job(env):
    job, = schedule(env, body(env, destination(env)))
    worker = Worker(env.settings, env.engine, ResourceClass.PUB, max_jobs=1, idle_exit_s=0)
    assert worker.run() == 0
    done, = actor_overview(env)["jobs"]
    assert done["id"] == job and done["state"] == "COMPLETED" and done["post_id"].startswith("mock:X:")


@pytest.mark.parametrize(("outcome", "state", "event"), [
    ("error", "FAILED", "REFUSED"), ("unknown", "PUBLISH_STATUS_UNKNOWN", "UNKNOWN"),
    ("wrong_identity", "PUBLISH_STATUS_UNKNOWN", "UNKNOWN"), ("missing_id", "PUBLISH_STATUS_UNKNOWN", "UNKNOWN"),
])
def test_negative_outcomes_no_replay_or_false_receipt(env, outcome, state, event):
    job, = schedule(env, body(env, destination(env)))
    seen = []

    def one_call(platform, *, package, media):
        seen.append(package["manifest_sha256"])
        if outcome in ("error", "unknown"):
            return providers.simulate(platform, package=package, media=media, outcome=outcome)
        response = providers.simulate(platform, package=package, media=media)
        if outcome == "wrong_identity":
            response["external_id"] = "90000"
        else:
            del response["post_id"]
        return response

    result = run_job(env, job, one_call)
    assert (result["state"], result["post_id"]) == (state, None)
    assert [e["kind"] for e in result["events"]] == ["SCHEDULED", "SUBMITTING", event]
    assert run_job(env, job, one_call) == result and len(seen) == 1
    if state == "PUBLISH_STATUS_UNKNOWN":
        with pytest.raises((InvalidTransition, ReviewError)):
            JobQueue(env.engine).requeue(job)
        with pytest.raises(ReviewError):
            schedule(env, body(env, destination(env)))


@pytest.mark.parametrize("change", ["revoke", "master", "scope", "rights"])
def test_rechecks_at_dispatch_and_stops_before_submission(env, change):
    d = destination(env)
    job, = schedule(env, body(env, d))
    if change == "revoke":
        assert hub.revoke(env.engine, env.account, d["id"], d["version"])["auth_state"] == "MOCK_REVOKED"
    elif change == "scope":
        hub.link(env.engine, env.account, {"platform": d["platform"], "external_id": d["external_id"],
                 "label": d["label"], "scopes": [], "expected_version": d["version"]})
    elif change == "rights":
        from test_s3_publication_readiness import set_rights
        set_rights(env, "UNKNOWN", None, None)
    else:
        flip(file_of(env, env.artifact))
    result = run_job(env, job, lambda *a, **k: pytest.fail("a changed package reached the provider"))
    assert result["state"] == "FAILED" and result["post_id"] is None
    assert "SUBMITTING" not in {e["kind"] for e in result["events"]}


def test_worker_crash_then_recovery_and_restore_never_send_again(env, tmp_path):
    job, = schedule(env, body(env, destination(env)))
    seen = []

    def die(platform, *, package, media):
        seen.append(platform)
        raise SystemExit("fixture worker stopped after remote dispatch")

    with pytest.raises(SystemExit):
        run_job(env, job, die)
    with write_transaction(env.engine) as conn:
        conn.execute(update(Job).where(Job.id == job).values(lease_expires_at=utcnow()-timedelta(minutes=1)))
    fresh = make_engine(env.settings.db_url)
    try:
        assert JobQueue(fresh).reclaim_expired() == [job]
        observed = hub.run_now(fresh, env.paths, env.account, job, adapter=die)
        assert seen == ["X"] and observed["state"] == "PUBLISH_STATUS_UNKNOWN" and observed["post_id"] is None
        assert [e["kind"] for e in observed["events"]] == ["SCHEDULED", "SUBMITTING", "UNKNOWN"]
    finally:
        fresh.dispose()
    backup = tmp_path / "backup.sqlite"
    restored = tmp_path / "restored.sqlite"
    backup_database(env.settings.db_path, backup)
    backup_database(backup, restored)
    with closing(sqlite3.connect(restored)) as db:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT state FROM jobs WHERE id=?", (job,)).fetchone() == ("PUBLISH_STATUS_UNKNOWN",)
        assert db.execute("SELECT kind FROM social_events WHERE job_id=? ORDER BY id", (job,)).fetchall() == [
            ("SCHEDULED",), ("SUBMITTING",), ("UNKNOWN",)]


def test_cancel_during_submit_retains_original_late_receipt(env):
    job, = schedule(env, body(env, destination(env)))
    def late(platform, *, package, media):
        parked = hub.cancel(env.engine, env.account, job)
        assert parked["state"] == "PUBLISH_STATUS_UNKNOWN" and parked["post_id"] is None
        return providers.simulate(platform, package=package, media=media)
    result = run_job(env, job, late)
    assert result["state"] == "COMPLETED" and result["post_id"].startswith("mock:X:")
    assert [e["kind"] for e in result["events"]] == ["SCHEDULED", "SUBMITTING", "UNKNOWN", "CONFIRMED"]


def test_dst_gap_fold_and_seasonal_offsets():
    for invalid in ["2027-03-14T02:30", "2027-11-07T01:30"]:
        with pytest.raises(ReviewError) as err:
            hub.scheduled_utc(invalid, "America/New_York")
        assert err.value.code == "SOCIAL_DST_TIME_AMBIGUOUS_OR_MISSING"
    for local, hour in [("2027-01-15T10:00", 15), ("2027-07-15T10:00", 14)]:
        assert hub.scheduled_utc(local, "America/New_York").hour == hour
    with pytest.raises(ReviewError):
        hub.scheduled_utc("2027-01-15T10:00", "missing/timezone")


def test_existing_0017_upgrades_with_restorable_snapshot(settings):
    settings.ensure_dirs()
    command.upgrade(alembic_config(settings.db_url), "0017")
    with closing(sqlite3.connect(settings.db_path)) as before:
        before.execute("CREATE TABLE fixture_preserved (content TEXT)")
        before.execute("INSERT INTO fixture_preserved VALUES ('existing owner data')")
        before.commit()
    backed = upgrade(settings.db_url, settings.db_path, settings.backups_dir)
    assert backed is not None and backed.exists()
    for path, revision, count in [(backed, "0017", 0), (settings.db_path, "0026", 1)]:
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT version_num FROM alembic_version").fetchone() == (revision,)
            assert db.execute("SELECT count(*) FROM sqlite_master WHERE name='social_events'").fetchone() == (count,)
            assert db.execute("SELECT content FROM fixture_preserved").fetchone() == ("existing owner data",)
            assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)


def test_mock_quota_is_per_account_and_platform_and_unknown_counts(env, monkeypatch):
    monkeypatch.setattr(hub, "MOCK_DAILY_LIMIT", 1)
    first, second = destination(env), destination(env, "2")
    original, blocked_job = schedule(env, body(env, first, second))
    def quota(account, platform):
        listing = hub.overview(env.engine, account, "UTC")
        return next(p["mock_quota"] for p in listing["providers"] if p["platform"] == platform)
    assert quota(env.account, "X")["remaining"] == 1
    def lost(platform, *, package, media):
        raise providers.ProviderUnknown("fixture lost response")
    status = run_job(env, original, lost)
    assert status["state"] == "PUBLISH_STATUS_UNKNOWN"
    assert run_job(env, original, lost) == status
    q = quota(env.account, "X")
    assert (q["limit"], q["remaining"], q["used"], q["live_remaining"]) == (1, 0, 1, None)
    blocked = run_job(env, blocked_job, lambda *a, **k: pytest.fail("budget exhausted before dispatch"))
    assert blocked["post_id"] is None and "SUBMITTING" not in {e["kind"] for e in blocked["events"]}
    assert quota(env.accounts["food"], "X")["used"] == quota(env.account, "YOUTUBE")["used"] == 0


def test_legacy_receipt_projection_distinguishes_fixture_oauth_and_local_record(env):
    """These are seeded ledger rows, including the OAUTH label. No consent or provider dispatch."""
    from factory.backend.core.ids import new_ulid
    from factory.backend.database.models import Publication, PublicationAttempt, QuotaLedgerEntry
    from factory.backend.jobs.queue import JobSpec, X_UPLOAD_STAGE, YOUTUBE_UPLOAD_STAGE
    from factory.backend.services.youtube_channels import save_channel

    queue = JobQueue(env.engine)
    expected = {}
    for i, credential in enumerate(("FIXTURE", "OAUTH")):
        channel = "UC" + str(i + 1) * 22
        connection = save_channel(env.engine, "gaming", channel)
        job = queue.enqueue(JobSpec(YOUTUBE_UPLOAD_STAGE, ResourceClass.PUB, {"channel": channel},
                                    account_id=env.account)).job_id
        publication_id, quota_id = new_ulid(), new_ulid()
        video_id = "abcdefghij" + str(i)
        with write_transaction(env.engine) as conn:
            conn.execute(Publication.__table__.insert().values(id=publication_id, account_id=env.account,
                connection_id=connection["id"], content_item_id=env.master["item_id"], edit_version_id=env.master["edit_id"],
                decision_id=env.master["decision_id"], rights_class="OWN", rights_version=1, generation=1, state="PREPARED"))
            conn.execute(QuotaLedgerEntry.__table__.insert().values(id=quota_id, provider="YOUTUBE", bucket="VIDEO_UPLOADS",
                operation="videos.insert", units=1, quota_day="2026-01-01", account_id=env.account, credential=credential,
                cost_source="local projection regression", outcome="OK"))
            conn.execute(PublicationAttempt.__table__.insert().values(publication_id=publication_id, job_id=job,
                quota_id=quota_id, decision_id=env.master["decision_id"], generation=1, rights_version=1,
                source_artifact_id=env.source_id, artifact_id=env.master["artifact_id"], sha256=env.master["sha256"],
                size_bytes=env.artifact["size_bytes"], rights_class="OWN", channel_id=channel,
                package_sha256="a" * 64, lease_digest="b" * 64, state="UPLOAD_ACCEPTED", video_id=video_id))
        expected[job] = ("FIXTURE" if credential == "FIXTURE" else "OPERATOR", credential, video_id)

    # A local X ID is shown only for a completed, confirmed receipt. It carries no independent live-readback claim.
    for i, (state, receipt, display) in enumerate([
        ("COMPLETED", {"phase": "POST_CONFIRMED", "post_id": "18246"}, "18246"),
        ("COMPLETED", {"phase": "MEDIA_READY", "post_id": "18247"}, None),
        ("COMPLETED", {"phase": "POST_CONFIRMED", "post_id": "garbled"}, None),
        ("PUBLISH_STATUS_UNKNOWN", {"phase": "POST_CONFIRMED", "post_id": "18248"}, None),
    ]):
        job = queue.enqueue(JobSpec(X_UPLOAD_STAGE, ResourceClass.PUB, {"user_id": str(101 + i)},
                                    account_id=env.account)).job_id
        with write_transaction(env.engine) as conn:
            conn.execute(update(Job).where(Job.id == job).values(state=state, result=receipt))
        expected[job] = ("OPERATOR", "LOCAL_RECORD", display)

    existing = actor_overview(env)["existing"]
    declared = [r for r in existing if r["job_id"] is None]
    assert len(declared) == 2 and all(r["provenance"] == "DECLARED" and r["post_id"] is None for r in declared)
    assert {r["job_id"]: (r["mode"], r["provenance"], r["post_id"]) for r in existing if r["job_id"]} == expected
    assert hub.overview(env.engine, env.accounts["food"], "UTC")["existing"] == []


def test_worker_revocation_records_typed_block_and_filters_legacy_raw_error(env):
    link = destination(env)
    job, = schedule(env, body(env, link))
    hub.revoke(env.engine, env.account, link["id"], link["version"])
    worker = Worker(env.settings, env.engine, ResourceClass.PUB, max_jobs=1, idle_exit_s=0)
    assert worker.run() == 0
    result, = actor_overview(env)["jobs"]
    assert result["id"] == job and result["state"] == "FAILED" and result["post_id"] is None
    assert result["error"] == "SOCIAL_GRANT_CHANGED"
    assert [event["kind"] for event in result["events"]] == ["SCHEDULED", "BLOCKED"]
    sentinel = "arbitrary-legacy-provider-diagnostic"
    with write_transaction(env.engine) as conn:
        conn.execute(update(Job).where(Job.id == job).values(last_error=sentinel))
    sanitized, = actor_overview(env)["jobs"]
    assert sanitized["error"] == "SOCIAL_MOCK_FAILED" and sentinel not in str(sanitized)


def test_ready_video_bound_to_link_and_exact_review_no_writes(env, tmp_path):
    a, b = destination(env, "201"), destination(env, "202")
    empty = destination(env, "203")
    hub.link(env.engine, env.accounts["food"], dict(platform="X", external_id="201", label="Other",
                                                  scopes=providers.CATALOG["X"]["required_scopes"]))
    url = "/api/accounts/gaming/social/ready-videos"
    with TestClient(create_app(env.settings, ui_dir=tmp_path / "none")) as client:
        assert client.get(url.replace("gaming", "unknown")).status_code == 404
        assert all(not d["videos"] for d in client.get(url).json()["destinations"])
        first, second = schedule(env, body(env, a, b))
        run_job(env, first)
        before = actor_overview(env)
        res = client.get(url)
        assert "no-store" in res.headers["cache-control"]
        data = res.json()
        assert data["account_slug"] == "gaming" and data["timezone"] == env.timezone
        videos = {d["id"]: d["videos"] for d in data["destinations"]}
        assert not videos[empty["id"]]
        card, = videos[a["id"]]
        other, = videos[b["id"]]
        assert card["delivery"]["mode"] == "MOCK" and card["delivery"]["state"] == "COMPLETED"
        assert card["delivery"]["confirmed_at"] is None and card["delivery"]["job_id"] == first
        assert other["delivery"]["state"] == "SCHEDULED" and other["delivery"]["job_id"] == second
        for key in ("item_id", "artifact_id", "edit_id", "sha256"):
            assert card[key] == other[key] == env.master[key]
        assert card["item_kind"] == "CLIP_EDIT"
        assert card["review_state"] == "APPROVED" and card["edit_version_no"] >= 1
        assert card["project"]["kind"] == "RUN" and card["project"]["id"] == card["run_id"]
        assert card["format"] == "mp4" and card["width"] > 0 and card["height"] > 0
        assert card["available"] and card["duration_us"] == env.artifact["media_info"]["duration_us"]
        assert "rel_path" not in res.text and "Owned clip" not in res.text and "scopes" not in res.text
        poster = client.get(card["poster_url"])
        assert poster.headers["content-type"] == "image/jpeg" and poster.content.startswith(b"\xff\xd8")
        assert client.get(card["poster_url"].replace("gaming", "food")).status_code == 404
        assert client.get(url.replace("gaming", "food")).json()["destinations"][0]["videos"] == []
        assert client.get(url).json() == data and actor_overview(env) == before
        flip(file_of(env, env.artifact))
        missing = client.get(url).json()["destinations"][0]["videos"][0]
        assert missing["artifact_id"] == card["artifact_id"] and not missing["available"]
        assert missing["poster_url"] is None and client.get(card["poster_url"]).status_code == 404
        assert actor_overview(env) == before


def test_ready_video_reschedule_cancellation_and_stale_review(env):
    from factory.backend.database.models import ContentItem
    from factory.backend.services.ready_videos import overview

    target = destination(env)
    old, = schedule(env, body(env, target, local_time="2035-02-01T12:00"))
    package = actor_overview(env)["jobs"][0]
    change = {"request_id": str(uuid4()), "expected_manifest_sha256": package["manifest_sha256"],
              "local_time": "2035-03-01T12:00", "timezone": env.timezone}
    new, = hub.reschedule(env.engine, env.paths, env.account, old, change, env.timezone)["jobs"]

    def current():
        data = overview(env.engine, env.paths, env.account, "gaming", env.timezone, posters=False)
        video, = data["destinations"][0]["videos"]
        return video

    video = current()
    assert video["delivery"]["job_id"] == new and video["poster_url"] is None
    hub.cancel(env.engine, env.account, new)
    assert current()["delivery"]["state"] == "CANCELLED"
    with write_transaction(env.engine) as conn:
        conn.execute(update(ContentItem).where(ContentItem.id == env.master["item_id"]).values(
            current_edit_version_id=None, current_review_decision_id=None, review_state="NEW"))
    stale = current()
    assert stale["review_state"] is None and stale["available"]
    assert stale["ready_at"] == video["ready_at"]


def test_ready_video_stable_top_three_preserves_unavailable_history(env):
    """Simulated historical assignments, including one master on two destinations."""
    from factory.backend.core.ids import hash_payload, new_ulid
    from factory.backend.database.models import Artifact
    from factory.backend.services.ready_videos import overview
    from factory.backend.services.social_daily_tables import entries

    a, b = destination(env), destination(env, "2")
    job, _ = schedule(env, body(env, a, b))
    ids = []
    with write_transaction(env.engine) as conn:
        original = conn.execute(select(Job.__table__).where(Job.id == job)).mappings().one()
        conn.execute(entries.insert().values(
            id=new_ulid(), account_id=env.account, day="2034-01-02", slot=1, profile_version=1,
            plan_id=str(uuid4()), plan_version=1, plan_sha256="b"*64, scheduled_at=env.now,
            brief={}, run_id=original.pipeline_id))
        for i in range(4):
            artifact_id, job_id = new_ulid(), new_ulid()
            ids.append(artifact_id)
            # Newest job is for an older master. A delivery time must not promote it.
            stamp = env.now + timedelta(hours=1 if i < 3 else -1)
            conn.execute(Artifact.__table__.insert().values(dict(env.artifact) | {
                "id": artifact_id, "created_at": stamp, "producer_key": hash_payload({"copy":i}),
                "state": "FAILED", "rel_path": f"missing/{artifact_id}.mp4"}))
            payload = dict(original.payload, artifact_id=artifact_id)
            del payload["manifest_sha256"]
            payload["manifest_sha256"] = hash_payload(payload)
            conn.execute(Job.__table__.insert().values(dict(original) | {
                "payload": payload, "id": job_id, "idempotency_key": hash_payload({"job":i}), "state": "FAILED"}))
            social_journal.append(conn, job_id, "SCHEDULED")
    data = overview(env.engine, env.paths, env.account, "gaming", env.timezone, posters=True)
    by_dest = {d["id"]: d["videos"] for d in data["destinations"]}
    assert [v["artifact_id"] for v in by_dest[a["id"]]] == list(reversed(ids[:3]))
    assert all(not v["available"] and v["review_state"] is None and v["delivery"]["state"] == "FAILED"
               for v in by_dest[a["id"]])
    other, = by_dest[b["id"]]
    assert other["project"]["kind"] == "DAILY" and other["available"] and other["review_state"] == "APPROVED"


def test_ready_video_invalid_associations_are_not_visible(env):
    from factory.backend.services.ready_videos import overview

    job, = schedule(env, body(env, destination(env)))
    with env.engine.connect() as conn:
        package = conn.scalar(select(Job.payload).where(Job.id == job))
    for key in ("connection_id", "external_id", "platform", "account_id", "edit_id", "item_id",
                "run_id", "artifact_id", "source_artifact_id", "sha256", "mode"):
        with write_transaction(env.engine) as conn:
            conn.execute(update(Job).where(Job.id == job).values(payload=package | {key: "wrong"}))
        assert not overview(env.engine, env.paths, env.account, "gaming", env.timezone,
                            posters=True)["destinations"][0]["videos"], key
