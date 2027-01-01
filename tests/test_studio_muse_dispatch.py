"""Queue cancellation must reach both offline Studio adapters before the first POST."""
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select, update

from factory.backend.core.ids import utcnow
from factory.backend.database.models import AICall
from factory.backend.jobs.control import set_kill_switch
from factory.backend.jobs.queue import JobQueue, LeaseLost
from factory.backend.review.service import ReviewError
from factory.backend.services import studio_muse, video_workflow
from factory.backend.workers.context import JobCancelled, JobContext
from test_studio_server_model import ROOT, UI, offline_only, ok, register, save, studio
from test_studio_video_workflow import VIDEO, post, prepare, request


def before_post(monkeypatch, change):
    send = httpx.Client.send

    def prepared(client, request, **kwargs):
        if request.method == "POST" and request.url.path == "/v1/videos":
            change()
        return send(client, request, **kwargs)

    monkeypatch.setattr(httpx.Client, "send", prepared)


def start(api, db, settings, server):
    if server:
        url, body = save(api, register(api))
    else:
        ok(api.post(ROOT + "/connect", headers=UI))
        plan = ok(api.post(ROOT, headers=UI, json={"prompt": "Same shot", "scenario": "normal"}))
        url, body = ROOT + "/" + plan["id"], {"confirmed": True, "sha256": plan["sha256"]}
    job = ok(api.post(url + "/run", headers=UI, json=body))["job_id"]
    queue = JobQueue(db)
    lease = queue.lease("dispatch", "CPU", job_id=job)
    queue.start(lease)
    return JobContext(lease, settings, db, "dispatch", None), url, body


@pytest.mark.parametrize("server", [False, True], ids=["muse", "server"])
@pytest.mark.parametrize("point", ["ledger", "prepared", "in_flight", "accepted"])
def test_cancel_before_and_during_mock_submission(studio, migrated, monkeypatch, server, point):
    api, db = studio
    ctx, url, body = start(api, db, migrated, server)
    job = ctx.lease.job_id
    queue = f"/api/queue/jobs/{job}"
    entries = []
    cancelled = []

    def cancel(at):
        if at != point or cancelled:
            return
        with db.connect() as conn:
            call = conn.execute(select(AICall.id, AICall.state).where(AICall.job_id == job)).one()
            assert call.state == "SUBMITTING"
        assert ok(api.post(queue + "/cancel", headers=UI))["cancelled"]
        assert ok(api.get(url))["state"] == "CANCELLED"
        assert not ctx.cancel.is_set()  # No heartbeat has informed the worker yet.
        cancelled.append(call.id)

    check = ctx.check_cancelled
    handle = httpx.MockTransport.handle_request

    def before_heartbeat():
        cancel("ledger")
        check()

    def transport(wire, request):
        # The receipt is written inside the handler and misses rejected entries.
        entries.append(request.method)
        cancel("in_flight")
        response = handle(wire, request)
        cancel("accepted")
        return response

    monkeypatch.setattr(ctx, "check_cancelled", before_heartbeat)
    before_post(monkeypatch, lambda: cancel("prepared"))
    monkeypatch.setattr(httpx.MockTransport, "handle_request", transport)
    with pytest.raises(LeaseLost):
        studio_muse._dispatch(ctx, None)
    assert len(cancelled) == 1
    assert entries == (["POST"] if point in ("in_flight", "accepted") else [])
    info = ok(api.get(url))
    assert info["state"] == "CANCELLED" and info["phase"] == "OUTCOME_UNKNOWN"
    assert not info["operation_id"] and not info["master"] and not info["review"]
    assert info["counts"] == dict(create=int(point == "accepted"), status=0, content=0)
    assert ok(api.post(url + "/run", headers=UI, json=body))["job_id"] == job
    assert api.post(queue + "/retry", headers=UI).status_code == 409
    with db.connect() as conn:
        call = conn.execute(select(AICall.__table__).where(AICall.job_id == job)).one()
        assert call.id == cancelled[0] and call.state == "SUBMITTING"
        assert call.provider_meta is None and not call.success and not call.finished_at


@pytest.mark.parametrize("change", ["lease", "worker_stop", "stop_all", "request", "operation", "cost"])
def test_prepared_mock_request_must_still_be_authorized(studio, migrated, monkeypatch, change):
    api, db = studio
    ctx, _, _ = start(api, db, migrated, server=False)
    job = ctx.lease.job_id

    def revoke():
        if change == "lease":
            assert JobQueue(db).reclaim_owned_by("dispatch", reason="worker exited") == [job]
        elif change == "worker_stop":
            ctx.cancel.set()
        elif change == "stop_all":
            set_kill_switch(db, True, actor="test")
        else:
            changed = {"request": dict(request_sha256="0" * 64),
                       "operation": dict(provider_meta={"id": "video_other"}),
                       "cost": dict(actual_cost_currency=None, actual_cost_micros=None)}
            with db.begin() as conn:
                assert conn.execute(update(AICall).where(AICall.job_id == job).values(**changed[change])).rowcount == 1

    before_post(monkeypatch, revoke)
    monkeypatch.setattr(httpx.MockTransport, "handle_request", lambda *_: pytest.fail("unexpected dispatch"))
    with pytest.raises({"lease": LeaseLost, "worker_stop": JobCancelled}.get(change, ReviewError)) as exc:
        studio_muse._dispatch(ctx, None)
    if isinstance(exc.value, ReviewError):
        assert exc.value.code == ("SOCIAL_FACTORY_STOPPED" if change == "stop_all" else "MUSE_OPERATION_CHANGED")


def test_scheduled_mock_rechecks_time_zone_after_request_preparation(studio, migrated, monkeypatch):
    api, db = studio
    now = utcnow().replace(second=0, microsecond=0)
    due = now + timedelta(minutes=5)
    monkeypatch.setattr(video_workflow, "utcnow", lambda: now)
    monkeypatch.setattr(video_workflow.daily, "_timezone", lambda *_: "UTC")
    plan = ok(post(api, VIDEO, prepare(api)))
    path = VIDEO + "/" + plan["id"] + "/run"
    job = ok(post(api, path, request(plan, due.strftime("%Y-%m-%dT%H:%M"))))["job_id"]
    queue = JobQueue(db)
    now = due
    lease = queue.lease("dispatch", "CPU", now=due, job_id=job)
    queue.start(lease, now=due)
    ctx = JobContext(lease, migrated, db, "dispatch", None)
    before_post(monkeypatch, lambda: monkeypatch.setattr(video_workflow.daily, "_timezone", lambda *_: "Asia/Tokyo"))
    monkeypatch.setattr(httpx.MockTransport, "handle_request", lambda *_: pytest.fail("unexpected dispatch"))
    with pytest.raises(ReviewError) as exc:
        studio_muse._dispatch(ctx, None)
    assert exc.value.code == "VIDEO_TIMEZONE_CHANGED"
