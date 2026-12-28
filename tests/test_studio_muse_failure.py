"""A failed, acknowledged Muse operation cannot authorize another generation."""
import httpx
import pytest
from sqlalchemy import select, update

from factory.backend.core.ids import sha256_hex
from factory.backend.core.process import current_identity
from factory.backend.creative import muse
from factory.backend.database.base import write_transaction
from factory.backend.database.models import AICall, Artifact, AuditLog, Job
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.retry import PermanentJobError
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import studio_muse
from factory.backend.workers.context import JobContext
from test_studio_muse import UI, execute, ok, prepare, studio
from test_studio_muse_recheck import expire

POLICY = {"code": "content_policy_violation", "retryable": False}
BUSY = {"code": "service_overloaded", "retryable": True}


def refuse(monkeypatch, error, after_read=None):
    original = muse.simulator

    def simulator(ctx, tools, inputs, record):
        wire = original(ctx, tools, inputs, record)

        def handle(request):
            if request.method == "POST":
                return wire.handle_request(request)
            op = request.url.path.split("/")[3]
            assert record("content" if request.url.path.endswith("/content") else "status", op)
            if after_read:
                after_read()
            return httpx.Response(200, json=dict(id=op, object="video", model=muse.MODEL,
                size="720x1280", seconds="15", status="failed", progress=0,
                error=dict(error, message="private fixture detail")))

        return httpx.MockTransport(handle)

    monkeypatch.setattr(muse, "simulator", simulator)


def ledger(db, job):
    with db.connect() as conn:
        return conn.execute(select(AICall.__table__).where(AICall.job_id == job)).one()


@pytest.mark.parametrize("manual,interrupt,error,kind", [
    (False, False, POLICY, "REJECTED"),
    (False, True, BUSY, "UNAVAILABLE"),
    (True, False, BUSY, "UNAVAILABLE"),
    (True, True, POLICY, "REJECTED"),
])
def test_failure_survives_reopen_and_never_resubmits(studio, migrated, monkeypatch, manual, interrupt, error, kind):
    api, db = studio
    if manual:
        url, job, payload, _ = expire(studio, migrated, monkeypatch, [("status", 429, "15")])
        ok(api.post(url + "/recheck", headers=UI, json=payload))
        body = {k: payload[k] for k in ("sha256", "confirmed")}
        before = ledger(db, job)
        assert (before.state, before.error_class) == ("OUTCOME_UNKNOWN", "TIMEOUT")
    else:
        url, body, job = prepare(api, "normal")
    refuse(monkeypatch, error)
    if interrupt:
        # Exit after the handler's ledger commit but before the Queue records FAILED.
        queue = JobQueue(db)
        owner = "W" * 26
        lease = queue.lease(owner, ResourceClass.CPU, job_id=job)
        queue.start(lease)
        with pytest.raises(PermanentJobError, match="MUSE_PROVIDER_FAILED"):
            studio_muse.worker(JobContext(lease, migrated, db, owner, current_identity()))
        committed = ledger(db, job)
        assert committed.state == "DEFINITE_FAILURE"
        db.dispose()
        assert queue.reclaim_owned_by(owner, reason="interrupted") == [job]
    execute(migrated, db, job)
    db.dispose()
    call = ledger(db, job)
    assert (call.state, call.error_class) == ("DEFINITE_FAILURE", kind)
    assert call.finished_at and not call.success and not call.output_sha256 and not call.error_message
    assert (call.actual_cost_micros, call.actual_cost_currency) == (0, "USD")
    if interrupt:
        assert call == committed
    if manual:
        assert call.id == before.id and call.provider_meta == before.provider_meta
    view = ok(api.get(url))
    assert view["state"] == "FAILED" and view["phase"] == "CHECK_REQUIRED" and not view["recheck"]
    assert view["operation_id"] == call.provider_meta["id"]
    assert not view["review"] and not view["master"] and not view["source_sha256"]
    assert view["counts"] == dict(create=1, status=2 if manual else 1, content=0)
    assert ok(api.post(url + "/run", headers=UI, json=body))["job_id"] == job
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    repeat = dict(body, job_id=job, operation_id=view["operation_id"])
    assert api.post(url + "/recheck", headers=UI, json=repeat).status_code == 409
    assert api.get(url.replace("gaming", "food")).status_code == 404
    assert ok(api.get(url)) == view
    with db.connect() as conn:
        assert conn.scalar(select(Job.last_error).where(Job.id == job)) == "PermanentJobError: MUSE_PROVIDER_FAILED"
        assert not conn.scalar(select(Job.id).where(Job.stage == "s2.approval_render"))
        assert not conn.scalar(select(Artifact.id).where(Artifact.id == job))
        details = conn.scalars(select(AuditLog.detail).where(AuditLog.entity_id == job)).all()
        assert "private fixture detail" not in repr((call, view, details))


@pytest.mark.parametrize("change", ["cancel", "binding", "operation", "receipt", "cost", "prompt"])
def test_late_failure_cannot_settle_changed_call(studio, migrated, monkeypatch, change):
    api, db = studio
    _, _, job = prepare(api, "normal")

    def race():
        if change == "cancel":
            assert JobQueue(db).cancel(job)
            return
        with write_transaction(db) as conn:
            if change == "receipt":
                conn.execute(update(AuditLog).where(AuditLog.entity_id == job, AuditLog.action == "create")
                             .values(detail={"binding": "0"*64}))
            else:
                patch = {"binding": dict(request_sha256="0"*64), "operation": dict(provider_meta={"id": "video_b"}),
                         "cost": dict(actual_cost_currency=None, actual_cost_micros=None),
                         "prompt": dict(prompt_sha256="0"*64)}
                conn.execute(update(AICall).where(AICall.job_id == job).values(**patch[change]))

    refuse(monkeypatch, POLICY, race)
    execute(migrated, db, job)
    call = ledger(db, job)
    assert call.state == "SUBMITTING" and not call.finished_at and not call.error_class
    with db.connect() as conn:
        state, reason = conn.execute(select(Job.state, Job.last_error).where(Job.id == job)).one()
        if change == "cancel":
            assert state == "CANCELLED"
        else:
            assert (state, reason) == ("FAILED", "PermanentJobError: MUSE_OPERATION_CHANGED")
        events = conn.scalars(select(AuditLog.action).where(AuditLog.entity_type == "muse_mock",
                              AuditLog.entity_id == job)).all()
        assert sorted(events) == ["create", "status"]


def test_changed_recheck_id_cannot_turn_timeout_into_refusal(studio, migrated, monkeypatch):
    api, db = studio
    url, job, payload, _ = expire(studio, migrated, monkeypatch, [("status", 503, "15")])
    ok(api.post(url + "/recheck", headers=UI, json=payload))
    before = ledger(db, job)

    def race():
        with write_transaction(db) as conn:
            state = conn.scalar(select(Job.result).where(Job.id == job))
            conn.execute(update(Job).where(Job.id == job).values(result=dict(state, recheck_id="video_b")))

    refuse(monkeypatch, BUSY, race)
    execute(migrated, db, job)
    assert ledger(db, job) == before
    with db.connect() as conn:
        assert conn.scalar(select(Job.last_error).where(Job.id == job)) == "PermanentJobError: MUSE_OPERATION_CHANGED"
    assert ok(api.get(url))["counts"] == dict(create=1, status=2, content=0)


def test_only_confirmed_muse_status_can_indicate_failure(tmp_path):
    inputs = muse.inputs("sample", "9:16")
    op = "video_sample"
    row = dict(id=op, object="video", model=muse.MODEL, prompt="sample", size="720x1280",
               seconds="15", status="failed", error=BUSY)
    digest = sha256_hex(b"sample")

    def client(**changes):
        return muse.MuseVideo(httpx.MockTransport(lambda _: httpx.Response(200, json=dict(row, **changes))))

    def read(provider, prompt_hash=digest):
        provider.receive(op, inputs, prompt_hash, tmp_path / "out", None)

    for change in (dict(id="video_b"), dict(object="other"), dict(model="other"), dict(prompt="other"),
                   dict(seconds=15), dict(size="1280x720"), dict(status="in_progress"), dict(status="completed"),
                   dict(error=None), dict(error={"code": "unknown", "retryable": True}),
                   dict(error=dict(BUSY, retryable=1)), dict(error=dict(POLICY, retryable=True))):
        with pytest.raises(muse.ResultError, match="^MUSE_(OPERATION_CHANGED|RESULT_MISMATCH)$"):
            read(client(**change))
    with pytest.raises(muse.ResultError, match="^MUSE_INVALID_ACK$"):
        client().create(inputs, "")
    with pytest.raises(muse.ResultError, match="^MUSE_RESULT_MISMATCH$"):
        read(client(), "0"*64)
    other = client()
    other.provider = "other"
    with pytest.raises(muse.ResultError, match="^MUSE_RESULT_MISMATCH$"):
        read(other)
    assert not list(tmp_path.iterdir())
