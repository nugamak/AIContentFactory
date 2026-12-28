"""The offline server and Muse may issue identical IDs, but never share receipts."""
from datetime import datetime

import httpx
import pytest
from sqlalchemy import select, update

from factory.backend.core.ids import sha256_hex, utcnow
from factory.backend.core.process import current_identity
from factory.backend.creative import muse, server_video
from factory.backend.creative.models import CreativeVersion
from factory.backend.database.base import write_transaction
from factory.backend.database.models import AICall, Artifact, Job
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.retry import PermanentJobError
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import studio_muse
from factory.backend.workers.context import JobContext
from test_studio_muse import ROOT, UI, execute, ok, studio
from test_studio_muse_failure import POLICY, ledger
from test_studio_server_model import FOOD, ORIGIN

OP = "video_shared"


def start(api, origin, *, root=ROOT, model=muse.MODEL, prompt="Same shot", scenario="normal"):
    body = dict(prompt=prompt, scenario=scenario)
    if origin:
        response = ok(api.post(root + "/server", headers=UI, json=dict(origin=origin, model=model)))
        body["server_id"] = response["server"]["id"]
    else:
        ok(api.post(root + "/connect", headers=UI))
    plan = ok(api.post(root, headers=UI, json=body))
    url, pin = root + "/" + plan["id"], dict(sha256=plan["sha256"], confirmed=True)
    job = ok(api.post(url + "/run", headers=UI, json=pin))["job_id"]
    return url, pin, job


def watch_provider(monkeypatch, *, first_wait=False, after_read=None):
    original = muse.simulator
    seen = []
    monkeypatch.setattr(muse, "new_ulid", lambda: "shared")

    def simulator(ctx, tools, inputs, record, **kwargs):
        wire = original(ctx, tools, inputs, record, **kwargs)

        def handle(request):
            seen.append((request.method, request.url.host, request.url.path))
            response = wire.handle_request(request)
            if request.method == "POST":
                return response
            if first_wait and len(seen) == 2:
                return httpx.Response(503, headers={"Retry-After": "15"})
            if after_read:
                after_read()
            row = dict(response.json(), status="failed", progress=0,
                       error=dict(POLICY, message="private fixture detail"))
            return httpx.Response(200, json=row)

        return httpx.MockTransport(handle)

    monkeypatch.setattr(muse, "simulator", simulator)
    return seen


def cannot_repeat(api, url, pin, job):
    before = ok(api.get(url))
    assert before["state"] == "FAILED"
    assert not any(before[field] for field in ("recheck", "source_sha256", "review", "master"))
    assert ok(api.post(url + "/run", headers=UI, json=pin))["job_id"] == job
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    if before["operation_id"]:
        body = dict(pin, job_id=job, operation_id=before["operation_id"])
        assert api.post(url + "/recheck", headers=UI, json=body).status_code == 409
    assert ok(api.get(url)) == before
    return before


@pytest.mark.parametrize("manual,interrupt", [(False, False), (False, True), (True, False), (True, True)])
def test_bound_server_refusal_is_final(studio, migrated, monkeypatch, manual, interrupt):
    api, db = studio
    now = utcnow().replace(microsecond=0)
    monkeypatch.setattr(studio_muse, "utcnow", lambda: now)
    seen = watch_provider(monkeypatch, first_wait=manual)
    url, pin, job = start(api, ORIGIN)
    if manual:
        execute(migrated, db, job)
        now = datetime.fromisoformat(ok(api.get(url))["poll_wait"]["deadline_at"])
        execute(migrated, db, job)
        assert ledger(db, job).error_class == "TIMEOUT"
        payload = dict(pin, job_id=job, operation_id=OP)
        ok(api.post(url + "/recheck", headers=UI, json=payload))
    if interrupt:
        queue, owner = JobQueue(db), "W" * 26
        lease = queue.lease(owner, ResourceClass.CPU, job_id=job)
        queue.start(lease)
        with pytest.raises(PermanentJobError, match="MUSE_PROVIDER_FAILED"):
            studio_muse.worker(JobContext(lease, migrated, db, owner, current_identity()))
        committed = ledger(db, job)
        db.dispose()
        assert queue.reclaim_owned_by(owner, reason="interrupted") == [job]
    execute(migrated, db, job)
    db.dispose()
    call = ledger(db, job)
    assert (call.provider, call.state, call.error_class) == ("server-video-mock", "DEFINITE_FAILURE", "REJECTED")
    assert call.finished_at and not call.success and not call.error_message and not call.output_sha256
    assert call.provider_meta["id"] == OP and call.actual_cost_micros == 0
    if interrupt:
        assert committed == call
    info = cannot_repeat(api, url, pin, job)
    assert info["phase"] == "CHECK_REQUIRED" and info["operation_id"] == OP
    assert info["blocking_reason"] == "PROVIDER_REJECTED"
    assert "private fixture detail" not in repr((call, info))
    assert info["counts"] == dict(create=1, status=1 + manual, content=0)
    assert seen == [("POST", "video.example.invalid", "/v1/videos")] + [
        ("GET", "video.example.invalid", "/v1/videos/" + OP)] * (1 + manual)
    with db.connect() as conn:
        assert not conn.scalar(select(Artifact.id))
        assert not conn.scalar(select(Job.id).where(Job.stage == "s2.approval_render"))


@pytest.mark.parametrize("first,second", [(None, ORIGIN), (ORIGIN, None), (ORIGIN, "https://other.invalid")])
def test_id_is_local_to_provider_and_origin(studio, migrated, monkeypatch, first, second):
    api, db = studio
    seen = watch_provider(monkeypatch)
    session = "first"
    monkeypatch.setattr(studio_muse, "_session", lambda: session)
    a, b = [start(api, origin, scenario="restart") for origin in (first, second)]
    for url, pin, job in (a, b):
        execute(migrated, db, job)
        info = ok(api.get(url))
        assert info["phase"] == "WAIT_RESTART" and info["operation_id"] == OP
    db.dispose()
    session = "second"
    for url, pin, job in (b, a):
        execute(migrated, db, job)
        info = cannot_repeat(api, url, pin, job)
        assert info["counts"] == dict(create=1, status=1, content=0)
        assert info.get("blocking_reason") == ("PROVIDER_REJECTED" if "server" in info else None)
        assert ledger(db, job).state == "DEFINITE_FAILURE"
    assert ledger(db, a[2]).subject_key != ledger(db, b[2]).subject_key
    hosts = [httpx.URL(origin or muse.OfflineVideo.origin).host for origin in (first, second)]
    assert seen == [("POST", host, "/v1/videos") for host in hosts] + [
        ("GET", host, "/v1/videos/" + OP) for host in reversed(hosts)]


@pytest.mark.parametrize("changes", [dict(model="demo/v2"), dict(root=FOOD), dict(prompt="Other shot")])
def test_same_origin_keeps_duplicate_guard(studio, migrated, monkeypatch, changes):
    api, db = studio
    seen = watch_provider(monkeypatch)
    first, _, old = start(api, ORIGIN, scenario="restart")
    execute(migrated, db, old)
    before = ok(api.get(first))
    url, pin, job = start(api, ORIGIN.upper() + ":443/", **changes)
    execute(migrated, db, job)
    db.dispose()
    assert ok(api.get(first)) == before and before["operation_id"] == OP
    info = cannot_repeat(api, url, pin, job)
    assert info["phase"] == "OUTCOME_UNKNOWN" and not info["operation_id"]
    assert info["blocking_reason"] == "OPERATION_CONFLICT"
    assert OP not in repr(info) and old not in repr(info) and before["id"] not in repr(info)
    if "root" in changes:
        assert before["account_id"] not in repr(info)
    assert info["counts"] == dict(create=1, status=0, content=0)
    assert ledger(db, job).state == "OUTCOME_UNKNOWN"
    assert seen == [("POST", "video.example.invalid", "/v1/videos")] * 2


@pytest.mark.parametrize("damage", [None, "missing", "foreign", "transport", "unexpected_meta"])
def test_operation_conflict_survives_worker_loss_only_with_bound_receipt(studio, migrated, monkeypatch, damage):
    api, db = studio
    seen = watch_provider(monkeypatch)
    first, _, old = start(api, ORIGIN, scenario="restart")
    execute(migrated, db, old)
    prior = ok(api.get(first))
    url, pin, job = start(api, ORIGIN, root=FOOD)
    queue, owner = JobQueue(db), "C" * 26
    lease = queue.lease(owner, ResourceClass.CPU, job_id=job)
    queue.start(lease)
    with pytest.raises(PermanentJobError, match="MUSE_OPERATION_CONFLICT"):
        studio_muse.worker(JobContext(lease, migrated, db, owner, current_identity()))
    # Lose the worker before Queue.fail records the exception.
    call = ledger(db, job)
    assert call.error_class == "BAD_RESPONSE" and call.provider_meta is None
    other = ledger(db, old)
    with write_transaction(db) as conn:
        if damage in ("missing", "foreign"):
            value = None if damage == "missing" else {"phase": "OUTCOME_UNKNOWN", "conflict_call_id": other.id}
            conn.execute(update(Job).where(Job.id == job).values(result=value))
        elif damage == "transport":
            conn.execute(update(AICall).where(AICall.id == call.id).values(error_class="TRANSPORT"))
        elif damage == "unexpected_meta":
            conn.execute(update(AICall).where(AICall.id == call.id).values(provider_meta={"session": "bad"}))
    committed = ledger(db, job)
    db.dispose()
    assert queue.reclaim_owned_by(owner, reason="lost worker") == [job]
    execute(migrated, db, job)
    db.dispose()
    info = cannot_repeat(api, url, pin, job)
    assert info["phase"] == "OUTCOME_UNKNOWN" and info["operation_id"] is None
    assert info.get("blocking_reason") == ("OPERATION_CONFLICT" if damage is None else None)
    assert info["counts"] == dict(create=1, status=0, content=0)
    assert all(value not in repr(info) for value in (OP, call.id, other.id, old, "conflict_call_id"))
    assert ok(api.get(first)) == prior and ledger(db, job) == committed
    assert seen == [("POST", "video.example.invalid", "/v1/videos")] * 2


@pytest.mark.parametrize("damage", ["profile", "provider"])
def test_unverifiable_old_origin_cannot_authorize_read(studio, migrated, monkeypatch, damage):
    api, db = studio
    seen = watch_provider(monkeypatch)
    first, _, old = start(api, ORIGIN, scenario="restart")
    execute(migrated, db, old)
    profile = ok(api.get(first))["server"]["id"]
    with write_transaction(db) as conn:
        if damage == "profile":
            conn.execute(update(CreativeVersion).where(CreativeVersion.document_id == profile).values(digest="0" * 64))
        else:
            conn.execute(update(AICall).where(AICall.job_id == old).values(provider=muse.PROVIDER))
    original = ledger(db, old)
    url, pin, job = start(api, "https://other.invalid")
    execute(migrated, db, job)
    info = cannot_repeat(api, url, pin, job)
    assert info["phase"] == "OUTCOME_UNKNOWN" and info["blocking_reason"] == "OPERATION_CONFLICT"
    assert ORIGIN not in repr(info)
    assert ledger(db, old) == original
    call = ledger(db, job)
    assert (call.state, call.error_class, call.provider_meta) == ("OUTCOME_UNKNOWN", "BAD_RESPONSE", None)
    assert [method for method, *_ in seen] == ["POST", "POST"]


def test_timeout_reclaim_keeps_one_status_check(studio, migrated, monkeypatch):
    api, db = studio
    now = utcnow().replace(microsecond=0)
    monkeypatch.setattr(studio_muse, "utcnow", lambda: now)
    seen = watch_provider(monkeypatch, first_wait=True)
    url, pin, job = start(api, ORIGIN)
    execute(migrated, db, job)
    now = datetime.fromisoformat(ok(api.get(url))["poll_wait"]["deadline_at"])
    queue, owner = JobQueue(db), "T" * 26
    lease = queue.lease(owner, ResourceClass.CPU, now=now, job_id=job)
    queue.start(lease)
    with pytest.raises(PermanentJobError, match="MUSE_POLL_TIMEOUT"):
        studio_muse.worker(JobContext(lease, migrated, db, owner, current_identity()))
    timed_out = ledger(db, job)
    db.dispose()
    assert queue.reclaim_owned_by(owner, reason="interrupted") == [job]
    execute(migrated, db, job)
    assert ledger(db, job) == timed_out
    waiting = ok(api.get(url))
    assert waiting["recheck"]["eligible"] and "blocking_reason" not in waiting
    assert [method for method, *_ in seen] == ["POST", "GET"]
    payload = dict(pin, job_id=job, operation_id=OP)
    ok(api.post(url + "/recheck", headers=UI, json=payload))
    execute(migrated, db, job)
    assert ledger(db, job).state == "DEFINITE_FAILURE"
    assert cannot_repeat(api, url, pin, job)["counts"] == dict(create=1, status=2, content=0)
    assert [method for method, *_ in seen] == ["POST", "GET", "GET"]


@pytest.mark.parametrize("conflict", [True, False])
def test_stop_message_requires_agreement_between_job_and_call(studio, migrated, monkeypatch, conflict):
    api, db = studio
    seen = watch_provider(monkeypatch)
    if conflict:
        _, _, other = start(api, ORIGIN, scenario="restart", prompt="Other binding")
        execute(migrated, db, other)
    url, _, job = start(api, ORIGIN)
    execute(migrated, db, job)
    current = ok(api.get(url))
    assert current["blocking_reason"] == ("OPERATION_CONFLICT" if conflict else "PROVIDER_REJECTED")
    expected = dict(current)
    del expected["blocking_reason"]
    original = ledger(db, job)
    requests = seen.copy()
    # Earlier records may lack a terminal receipt. Neither side alone proves the cause.
    for fields in (dict(state="SUBMITTING", finished_at=None, error_class=None),
                   dict(error_class="TRANSPORT" if conflict else "UNAVAILABLE")):
        with write_transaction(db) as conn:
            conn.execute(update(AICall).where(AICall.job_id == job).values(**fields))
        assert ok(api.get(url)) == expected
        with write_transaction(db) as conn:
            conn.execute(update(AICall).where(AICall.job_id == job).values(
                state=original.state, finished_at=original.finished_at, error_class=original.error_class))
    if conflict:
        # A conflicting receipt cannot override the job. A completed legacy pair remains valid.
        other_call = ledger(db, other)
        with write_transaction(db) as conn:
            conn.execute(update(Job).where(Job.id == job).values(
                result={"phase": "OUTCOME_UNKNOWN", "conflict_call_id": other_call.id}))
        assert ok(api.get(url)) == expected
        with write_transaction(db) as conn:
            conn.execute(update(Job).where(Job.id == job).values(result=None))
        assert ok(api.get(url)) == current
    with write_transaction(db) as conn:
        conn.execute(update(Job).where(Job.id == job).values(last_error="PermanentJobError: MUSE_RESULT_MISMATCH"))
    assert ok(api.get(url)) == expected
    assert seen == requests


@pytest.mark.parametrize("change", ["cancel", "key", "provider", "cost"])
def test_server_refusal_is_fenced(studio, migrated, monkeypatch, change):
    api, db = studio
    _, _, job = start(api, ORIGIN)

    def race():
        if change == "cancel":
            assert JobQueue(db).cancel(job)
            return
        mutations = {"key": dict(subject_key="0" * 64), "provider": dict(provider=muse.PROVIDER),
                     "cost": dict(actual_cost_currency=None, actual_cost_micros=None)}
        with write_transaction(db) as conn:
            conn.execute(update(AICall).where(AICall.job_id == job).values(**mutations[change]))

    seen = watch_provider(monkeypatch, after_read=race)
    execute(migrated, db, job)
    call = ledger(db, job)
    assert call.state == "SUBMITTING" and not call.finished_at and not call.error_class
    with db.connect() as conn:
        state, reason = conn.execute(select(Job.state, Job.last_error).where(Job.id == job)).one()
        if change == "cancel":
            assert state == "CANCELLED"
        else:
            assert (state, reason) == ("FAILED", "PermanentJobError: MUSE_OPERATION_CHANGED")
    assert [method for method, *_ in seen] == ["POST", "GET"]


def test_server_only_recognizes_the_bound_policy_refusal(tmp_path):
    server, key = server_video.profile(ORIGIN, muse.MODEL), "a" * 64
    inputs = server_video.inputs(server, "shot", "9:16")
    row = dict(id=OP, model=muse.MODEL, object="video", request_key=key,
               size="720x1280", seconds="15", status="failed", error=POLICY)

    def client(**changes):
        wire = httpx.MockTransport(lambda _: httpx.Response(200, json=row | changes))
        return server_video.ServerVideo(server, wire, key)

    def receive(**changes):
        client(**changes).receive(OP, inputs, sha256_hex(b"shot"), tmp_path / "out", None)

    with pytest.raises(muse.OperationFailed):
        receive()
    with pytest.raises(muse.ResultError, match="MUSE_INVALID_ACK"):
        client().create(inputs, "")
    for fields in (dict(id="video_b"), dict(request_key=None), dict(request_key="b" * 64), dict(model="other"),
                   dict(prompt="different"), dict(seconds=15), dict(status="completed"), dict(progress=False),
                   dict(output="other"), dict(error=dict(POLICY, retryable=True)), dict(error=dict(POLICY, retryable=0)),
                   dict(error=dict(POLICY, code="service_overloaded")), dict(error=dict(POLICY, code="unknown"))):
        with pytest.raises(muse.ResultError, match="^MUSE_(OPERATION_CHANGED|RESULT_MISMATCH)$"):
            receive(**fields)
    assert not list(tmp_path.iterdir())
