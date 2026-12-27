"""Delayed provider reads on the existing Studio worker and mock transport."""
from datetime import datetime, timedelta
from email.utils import format_datetime
from hashlib import sha256

import httpx
import pytest
from sqlalchemy import select, update

from factory.backend.core.ids import utcnow
from factory.backend.creative import muse
from factory.backend.database.base import write_transaction
from factory.backend.database.models import AICall, Job
from factory.backend.services import studio_muse
from test_studio_muse import UI, execute, media_settings, ok, prepare, studio


def replies(monkeypatch, faults):
    """Record failed reads at the simulator too. Never generate media for a failed download."""
    original = muse.simulator

    def simulator(ctx, tools, inputs, record):
        wire = original(ctx, tools, inputs, record)

        def handle(request):
            event = "content" if request.url.path.endswith("/content") else "status"
            if request.method == "GET" and faults and faults[0][0] == event:
                _, code, delay = faults.pop(0)
                if code == 200:
                    row = wire.handle_request(request).json()
                    return httpx.Response(200, json=dict(row, status=delay))
                operation = request.url.path.split("/")[3]
                assert record(event, operation)
                return httpx.Response(code, headers={"Retry-After": delay})
            return wire.handle_request(request)

        return httpx.MockTransport(handle)

    monkeypatch.setattr(muse, "simulator", simulator)


def test_delayed_video_survives_restart_and_read_failures(studio, migrated, monkeypatch):
    api, db = studio
    url, body, job = prepare(api, "restart")
    now = utcnow().replace(microsecond=0)
    monkeypatch.setattr(studio_muse, "utcnow", lambda: now)
    monkeypatch.setattr(muse, "utcnow", lambda: now)
    monkeypatch.setattr(studio_muse, "_session", lambda: "first")
    execute(migrated, db, job)
    op = ok(api.get(url))["operation_id"]
    assert op
    monkeypatch.setattr(studio_muse, "_session", lambda: "second")
    faults = [("status", 200, "queued")] + [("status", 200, "in_progress")] * 3
    date = format_datetime(now + timedelta(seconds=115), usegmt=True)
    faults.extend([("status", 429, "25"), ("status", 503, date), ("content", 503, "18")])
    replies(monkeypatch, faults)
    deadline = now.timestamp() + studio_muse.POLL_WINDOW_S
    for delay, reason in [(15, "PENDING")] * 4 + [(25, "HTTP_429"), (30, "HTTP_503"), (18, "HTTP_503")]:
        execute(migrated, db, job)
        view = ok(api.get(url))
        assert view["phase"] == "POLLING" and view["operation_id"] == op and not view["review"]
        assert view["counts"]["create"] == 1
        wait = view["poll_wait"]
        assert wait["reason"] == reason and wait["timing"] == "SCHEDULED"
        assert wait["content"] is (delay == 18)
        assert datetime.fromisoformat(wait["deadline_at"]).timestamp() == deadline
        with db.connect() as conn:
            row = conn.execute(select(Job.__table__).where(Job.id == job)).one()
            assert row.state == "WAITING_RESOURCE" and row.attempts == 0
            assert (row.next_attempt_at - row.updated_at).total_seconds() == delay
            assert row.result["poll_deadline"] == deadline
            assert datetime.fromisoformat(wait["next_poll_at"]).timestamp() == max(
                row.next_attempt_at.timestamp(), row.result["poll_after"])
        assert ok(api.post(url + "/run", headers=UI, json=body))["job_id"] == job
        assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
        if delay == 25:
            db.dispose()
            monkeypatch.setattr(studio_muse, "_session", lambda: "third")
            execute(migrated, db, job)  # early reclaim must still respect Retry-After
            reopened = ok(api.get(url))
            assert reopened["poll_wait"]["reason"] == reason and reopened["counts"] == view["counts"]
            assert reopened["poll_wait"]["deadline_at"] == wait["deadline_at"]
            assert reopened["operation_id"] == op
        now += timedelta(seconds=delay)
    assert not faults
    execute(migrated, db, job)
    with db.connect() as conn:
        render = conn.execute(select(Job.id).where(Job.stage == "s2.approval_render")).scalar_one()
    execute(media_settings(migrated), db, render)
    execute(migrated, db, job)
    ready = ok(api.get(url))
    assert ready["poll_wait"] is None
    assert ready["phase"] == "READY" and ready["operation_id"] == op
    assert ready["counts"] == dict(create=1, status=8, content=2)
    item = ready["review"]["item_id"]
    route = f"/api/accounts/gaming/content-items/{item}/approval-renders/{ready['master']['id']}"
    mp4 = api.get(route)
    assert mp4.status_code == 200 and sha256(mp4.content).hexdigest() == ready["master"]["sha256"]
    assert api.get(route.replace("gaming", "food")).status_code == 404


def test_deadline_survives_restart_without_early_get_or_new_create(studio, migrated, monkeypatch):
    api, db = studio
    url, body, job = prepare(api, "normal")
    now = utcnow()
    monkeypatch.setattr(studio_muse, "utcnow", lambda: now)
    replies(monkeypatch, [("status", 429, "9" * 5000)])
    execute(migrated, db, job)
    before = ok(api.get(url))
    assert before["poll_wait"]["timing"] == "NO_POLL" and before["poll_wait"]["next_poll_at"] is None
    with db.connect() as conn:
        row = conn.execute(select(Job.__table__).where(Job.id == job)).one()
        assert (row.next_attempt_at - row.updated_at).total_seconds() == studio_muse.POLL_WINDOW_S
    db.dispose()
    now += timedelta(seconds=studio_muse.POLL_WINDOW_S)
    expired = ok(api.get(url))["poll_wait"]
    assert expired["timing"] == "EXPIRED" and expired["next_poll_at"] is None
    execute(migrated, db, job)
    after = ok(api.get(url))
    assert after["state"] == "FAILED" and after["phase"] == "CHECK_REQUIRED"
    assert after["poll_wait"] is None
    assert after["operation_id"] == before["operation_id"] and not after["review"]
    assert after["counts"] == dict(create=1, status=1, content=0)
    with db.connect() as conn:
        assert conn.scalar(select(AICall.state).where(AICall.job_id == job)) == "OUTCOME_UNKNOWN"
    assert ok(api.post(url + "/run", headers=UI, json=body))["job_id"] == job
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    assert ok(api.get(url)) == after


@pytest.mark.parametrize("code", [429, 503])
def test_create_errors_are_never_pollable(studio, migrated, monkeypatch, code):
    api, db = studio
    url, body, job = prepare(api, "normal")
    original = muse.simulator

    def reject(*args):
        wire = original(*args)

        def handle(request):
            wire.handle_request(request)
            return httpx.Response(code, headers={"Retry-After": "30"})

        return httpx.MockTransport(handle)

    monkeypatch.setattr(muse, "simulator", reject)
    execute(migrated, db, job)
    info = ok(api.get(url))
    assert info["phase"] == "OUTCOME_UNKNOWN" and info["state"] == "FAILED"
    assert info["poll_wait"] is None
    assert info["counts"] == dict(create=1, status=0, content=0)
    assert ok(api.post(url + "/run", headers=UI, json=body))["job_id"] == job
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    assert ok(api.get(url)) == info


@pytest.mark.parametrize("header", ["", "0", "-1", "invalid", "Wed, 21 Oct 2015 07:28:00 GMT"])
def test_missing_or_unusable_retry_after_does_not_spin(header):
    assert muse._retry_delay(header) == 15


def test_cancel_during_content_backoff_stops_reads(studio, migrated, monkeypatch):
    api, db = studio
    url, body, job = prepare(api, "normal")
    replies(monkeypatch, [("content", 429, "30")])
    execute(migrated, db, job)
    held = ok(api.get(url))
    assert held["phase"] == "POLLING" and not held["review"]
    assert held["poll_wait"]["reason"] == "HTTP_429" and held["poll_wait"]["content"]
    assert ok(api.post(f"/api/queue/jobs/{job}/cancel", headers=UI))["cancelled"]
    assert ok(api.post(url + "/run", headers=UI, json=body))["job_id"] == job
    execute(migrated, db, job)
    stopped = ok(api.get(url))
    assert stopped["state"] == "CANCELLED" and stopped["phase"] == "CHECK_REQUIRED"
    assert stopped["poll_wait"] is None
    assert stopped["counts"] == held["counts"] == dict(create=1, status=1, content=1)
    assert stopped["operation_id"] == held["operation_id"] and not stopped["master"]


def test_permanent_read_error_does_not_start_polling(studio, migrated, monkeypatch):
    api, db = studio
    url, _, job = prepare(api, "normal")
    replies(monkeypatch, [("status", 403, "15")])
    execute(migrated, db, job)
    stopped = ok(api.get(url))
    assert stopped["state"] == "FAILED" and stopped["phase"] == "CHECK_REQUIRED"
    assert stopped["counts"] == dict(create=1, status=1, content=0)


def test_legacy_wait_uses_queue_floor_and_never_exposes_arbitrary_errors(studio, migrated, monkeypatch):
    api, db = studio
    url, _, job = prepare(api, "normal")
    now = utcnow()
    monkeypatch.setattr(studio_muse, "utcnow", lambda: now)
    replies(monkeypatch, [("status", 503, "20")])
    execute(migrated, db, job)
    due = now + timedelta(seconds=60)
    with write_transaction(db) as conn:
        old = conn.scalar(select(Job.result).where(Job.id == job))
        del old["poll_reason"], old["poll_content"]
        conn.execute(update(Job).where(Job.id == job).values(result=old, next_attempt_at=due))
    db.dispose()
    wait = ok(api.get(url))["poll_wait"]
    assert wait["reason"] == "HTTP_503" and wait["next_poll_at"] == due.isoformat()
    assert api.get(url.replace("gaming", "food")).status_code == 404
    now = due
    with write_transaction(db) as conn:
        conn.execute(update(Job).where(Job.id == job).values(last_error="private diagnostic"))
    response = api.get(url)
    assert "private diagnostic" not in response.text
    view = ok(response)
    assert view["poll_wait"]["reason"] == "RESUMING" and view["poll_wait"]["timing"] == "DUE"
    assert view["counts"] == dict(create=1, status=1, content=0)
