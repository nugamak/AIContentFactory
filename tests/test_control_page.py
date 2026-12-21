"""Local owner projection and clock-controlled production ticks. Never send or generate media."""
from datetime import datetime, timezone
from hashlib import sha256
from time import perf_counter

import pytest
from sqlalchemy import event, func, select

from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Account, Job, PlatformConnection
from factory.backend.jobs.control import set_kill_switch
from factory.backend.jobs.queue import JobQueue, JobSpec, enqueue_in
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import social_daily as daily
from factory.backend.services.control_page import page
from factory.backend.services.social_tables import links
from factory.backend.workers.context import JobContext
from test_creative_library import UI, studio  # noqa: F401
from test_daily_owned_artwork import artwork
from test_daily_slots import put
from test_social_daily import configure, creative, ok
from test_pipeline_prepare import tools_or_skip
from test_story_workflow import URL, quote

ROOT = "/api/autopilot/accounts"


def by_slug(api):
    response = api.get(ROOT)
    assert response.headers["cache-control"] == "private, no-store"
    data = ok(response)
    assert data["schema"] == "factory.control/1" and data["checked_at"]
    return {row["slug"]: row for row in data["items"]}


def test_link_counts_slots_binding_and_pause_are_read_only(studio):
    api, engine = studio
    body = artwork(api)
    put(api, body)
    pin = ok(api.post(URL, headers=UI, json=quote(api)))
    with write_transaction(engine) as conn:
        account = daily._account(conn, "gaming")
        conn.execute(links.insert().values(id=new_ulid(), account_id=account, platform="X",
                     label="private-label", external_id="private-id", auth_state="MOCK_GRANTED", scopes=[], version=1))
        conn.execute(PlatformConnection.__table__.insert().values(id=new_ulid(), account_id=account,
                     platform="YOUTUBE", channel_id="private-channel", selected=True))
        before = conn.scalar(select(func.count()).select_from(Job))
    rows = by_slug(api)
    item = rows["gaming"]
    assert item["daily_goal"] == 2 and len(item["slots"]) == 2
    assert item["next_run_at"] == min(s["next"] for s in item["slots"])
    assert item["workflow_id"] == pin["id"] and item["version_id"] == pin["version"]
    assert item["workflow_sha256"] == pin["sha256"]
    assert rows["food"]["social_profiles"] == [] and rows["food"]["workflow_id"] is None
    assert item["social_profiles"] == [{"platform":"YOUTUBE", "kind":"DECLARED", "count":1},
                                      {"platform":"X", "kind":"MOCK", "count":1}]
    assert "private-" not in str(rows)
    assert item["confirmed_deliveries"] is None and item["spend"] is None
    assert item["permissions"] == {"read": True, "bulk": False, "publish": False}
    set_kill_switch(engine, True, actor="fixture")
    assert by_slug(api)["gaming"]["next_run_at"] is None
    assert ok(api.get(ROOT))["paused"]
    set_kill_switch(engine, False, actor="fixture")
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(Job)) == before
    put(api, dict(body, expected_version=2, local_time="12:01"))
    assert by_slug(api)["gaming"]["workflow_id"] is None
    assert api.get(ROOT+"?limit=51").status_code == api.get(ROOT+"?limit=0").status_code == 422


def test_two_profiles_recover_their_own_occurrence_after_lost_ack(studio, migrated, monkeypatch):
    api, engine = studio
    clock = datetime(2026, 12, 21, tzinfo=timezone.utc)
    monkeypatch.setattr(daily, "utcnow", lambda: clock)
    plans = {}
    for slug, start in (("gaming", "14:10"), ("food", "15:30")):
        _, plans[slug] = creative(api, slug)
        configure(api, slug, plans[slug], local_time=start)
    before = by_slug(api)
    assert before["gaming"]["slots"][0]["time"] == "14:10"
    assert before["food"]["slots"][0]["time"] == "15:30"
    created = {}
    for slug in sorted(plans, key=lambda a: before[a]["next_run_at"]):
        tick, = before[slug]["jobs"]
        key = tick["job_id"]
        with engine.connect() as conn:
            clock = conn.scalar(select(Job.next_attempt_at).where(Job.id == key))
        queue = JobQueue(engine, retry_base_s=0)
        first = queue.lease("first", ResourceClass.CPU, now=clock, job_id=key)
        queue.start(first, now=clock)
        result = daily.tick(JobContext(first, migrated, engine, "first", None))
        created[slug] = result["preview_job_id"]
        assert queue.reclaim_owned_by("first", now=clock, reason="lost tick acknowledgement") == [key]
        engine.dispose()
        queue = JobQueue(engine, retry_base_s=0)
        resumed = queue.lease("resumed", ResourceClass.CPU, now=clock, job_id=key)
        queue.start(resumed, now=clock)
        replay = daily.tick(JobContext(resumed, migrated, engine, "resumed", None))
        assert replay == {"outcome": "PROFILE_CHANGED"}
        queue.complete(resumed, replay, now=clock)
    with engine.connect() as conn:
        rows = by_slug(api)
        for slug, preview in created.items():
            account = daily._account(conn, slug)
            assert conn.execute(select(daily.entries.c.plan_id).where(
                daily.entries.c.account_id == account)).one() == (plans[slug],)
            assert conn.execute(select(Job.id).where(Job.account_id == account, Job.stage == daily.PREVIEW)).one() == (preview,)
            assert rows[slug]["next_run_at"] > before[slug]["next_run_at"]
            assert set(created.values()).intersection(j["job_id"] for j in rows[slug]["jobs"]) == {preview}

    # Let both independent CPU jobs render a timing preview, then lose the first acknowledgement.
    # This proves the scheduler and the local handoff only. It is not AI generation.
    tools_or_skip(migrated)
    for slug, key in created.items():
        queue = JobQueue(engine, retry_base_s=0)
        clock = max(clock, utcnow(), queue.get(key)["next_attempt_at"])
        lease = queue.lease("preview", ResourceClass.CPU, now=clock, job_id=key)
        queue.start(lease, now=clock)
        result = daily.preview_worker(JobContext(lease, migrated, engine, "preview", None))
        assert result["mode"] == "MOCK_TIMING"
        if slug == "gaming":
            assert queue.reclaim_owned_by("preview", reason="lost preview acknowledgement", now=clock) == [key]
            engine.dispose()
            queue = JobQueue(engine, retry_base_s=0)
            lease = queue.lease("again", ResourceClass.CPU, now=clock, job_id=key)
            queue.start(lease, now=clock)
            with monkeypatch.context() as m:
                m.setattr(daily.TimingPreview, "render", lambda *args: pytest.fail("duplicate FFmpeg render"))
                assert daily.preview_worker(JobContext(lease, migrated, engine, "again", None)) == result
        queue.complete(lease, result, now=clock)
        data = daily.preview_bytes(engine, slug, lease.payload["entry_id"])
        assert data[4:8] == b"ftyp" and sha256(data).hexdigest() == result["sha256"]
        with pytest.raises(daily.ReviewError):
            daily.preview_bytes(engine, "gaming" if slug == "food" else "food", lease.payload["entry_id"])


@pytest.mark.parametrize("size", [10, 40, 100])
def test_synthetic_pages_use_bounded_reads_and_scope(size, studio):
    api, engine = studio
    expected = {}
    with write_transaction(engine) as conn:
        for i in range(size):
            account, slug = new_ulid(), f"zz-{i:03}"
            conn.execute(Account.__table__.insert().values(id=account, slug=slug, name=slug))
            job = enqueue_in(conn, JobSpec(daily.PREVIEW, ResourceClass.CPU,
                             {"account_id":account,"private":"secret-fixture"}, account_id=account))
            expected[slug] = job.job_id
        conn.execute(Account.__table__.insert().values(id=new_ulid(), slug="zz-archived",
                     name="Archived", status="ARCHIVED"))
        before = conn.scalar(select(func.count()).select_from(Job))
    statements = []

    def observe(conn, cursor, statement, params, context, many):
        statements.append(statement.split()[0].upper())

    event.listen(engine, "before_cursor_execute", observe)
    start = perf_counter()
    found = {}
    cursor = "zz-"
    pages = 0
    try:
        while cursor:
            result = page(engine, cursor, 20)
            pages += 1
            assert 0 < len(result["items"]) <= 20 and "secret-fixture" not in str(result)
            for item in result["items"]:
                job, = item["jobs"]
                assert item["slug"] not in found
                found[item["slug"]] = job["job_id"]
            cursor = result["next_after"]
    finally:
        event.remove(engine, "before_cursor_execute", observe)
    print(f"Synthetic {size}, {pages} pages, {len(statements)} DB reads, {(perf_counter()-start)*1000:.1f} ms")
    assert found == expected and pages == (size+19)//20
    assert len(statements) <= 10*pages and set(statements) <= {"SELECT", "BEGIN", "PRAGMA"}
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(Job)) == before
