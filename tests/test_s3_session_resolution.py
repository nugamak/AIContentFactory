"""Durable settlement requires a fresh observation of the original session and a separate read reservation."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import httpx
import pytest
from sqlalchemy import select, update

from factory.backend.database.models import AuditLog, QuotaLedgerEntry
from factory.backend.discovery.config import youtube_config
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import audit, publication_attempts as attempts
from test_s3_bound_upload_sessions import (
    FAKE_BEARER, REMOTE_VIDEO, URI, approved, book_fixture, inspect, location, media, prepare_env,
    prepared, s2, scenario, worker,
)


@pytest.fixture
def parked(s2, worker):
    grant, queue, lease, _, store = worker
    claim = store.begin(s2.paths, lease.job_id, lease.token, grant, reserve_in=book_fixture(s2.account),
                        initiate=lambda metadata, size: location())
    queue.release_owned_by(lease.worker_uuid, reason="fixture worker stopped")
    return grant, queue, lease, store, claim


def confirmed(grant, vid=REMOTE_VIDEO):
    return {"kind": "youtube#video", "id": vid, "snippet": {"channelId": grant.channel_id},
            "status": {"uploadStatus": "uploaded", "privacyStatus": "private"}}


def resolve(s2, parked, handle, actor="ui"):
    grant, _, _, store, claim = parked
    config = youtube_config(s2.settings.configs_dir)
    config = config.model_copy(update={"operations": {**config.operations, "resumable.status": config.operations["videos.list"]}})
    return store.resolve(s2.settings, grant, claim.publication_id, claim.quota_id, actor=actor, access_token=FAKE_BEARER,
                         transport=httpx.MockTransport(handle), quota_config=config)


def events(engine):
    with engine.connect() as conn:
        return conn.scalars(select(AuditLog.detail).where(AuditLog.action == "publication.reconcile")).all()


def bookings(engine):
    with engine.connect() as conn:
        return conn.execute(select(QuotaLedgerEntry.id, QuotaLedgerEntry.operation, QuotaLedgerEntry.outcome,
                                   QuotaLedgerEntry.http_status).order_by(QuotaLedgerEntry.id)).all()


def late_original(s2, parked, vid):
    grant, _, _, _, claim = parked
    def settle(conn, ticket):
        conn.execute(update(QuotaLedgerEntry).where(QuotaLedgerEntry.id == ticket.id)
                     .values(outcome=ticket.outcome, http_status=ticket.http_status))
    return attempts.record_accepted_response(s2.engine, grant.account_id, claim.publication_id, claim.quota_id, http_status=201,
                                              video=confirmed(grant, vid), settle_in=settle)


def test_resolve_parks_no_second_job_and_preserves_source_of_both_http_outcomes(s2, parked, scenario):
    grant, queue, lease, _, claim = parked
    observed = resolve(s2, parked, lambda req: httpx.Response(200, json=confirmed(grant)))
    assert (observed.reason, observed.video_id) == ("SESSION_VIDEO", REMOTE_VIDEO)
    assert bookings(s2.engine) == [(claim.quota_id, "videos.insert", "RESERVED", None),
                                    (observed.read_quota_id, "resumable.status", "OK", 200)]
    assert events(s2.engine) == [{"account_id": s2.account, "generation": 1, "source": "SESSION_VIDEO",
                                  "upload_quota_id": claim.quota_id, "read_quota_id": observed.read_quota_id}]
    assert URI not in str(events(s2.engine)) and REMOTE_VIDEO not in str(events(s2.engine))
    assert queue.get(lease.job_id)["result"] == {"publication_id": claim.publication_id, "video_id": REMOTE_VIDEO, "state": "UPLOAD_ACCEPTED"}
    assert queue.get(lease.job_id)["state"] == "COMPLETED" and queue.lease("replacement", ResourceClass.PUB) is None
    api, path, _ = scenario
    def visible_jobs(account):
        response = api.get("/api/queue/jobs", params={"account": account})
        assert response.status_code == 200
        return [job for job in response.json()["jobs"] if job["id"] == lease.job_id]
    [completed] = visible_jobs("gaming")
    assert (completed["pipeline_step"], completed["state"]) == ("publish", "COMPLETED")
    assert visible_jobs("food") == []
    receipt = api.get(path + "/submission").json()
    assert receipt["attempt"]["state"] == "UPLOAD_ACCEPTED" and receipt["attempt"]["video_id"] == REMOTE_VIDEO
    assert api.get(path.replace("/gaming/", "/food/") + "/submission").status_code == 404
    replay = resolve(s2, parked, lambda _: pytest.fail("Replay reached Google"))
    assert (replay.reason, replay.video_id) == ("EXISTING_RECEIPT", REMOTE_VIDEO)
    assert len(bookings(s2.engine)) == 2 and len(events(s2.engine)) == 1
    assert late_original(s2, parked, REMOTE_VIDEO) == REMOTE_VIDEO
    assert bookings(s2.engine) == [(claim.quota_id, "videos.insert", "OK", 201),
                                    (observed.read_quota_id, "resumable.status", "OK", 200)]
    assert len(events(s2.engine)) == 1


def test_concurrent_resolution_only_sends_one_status_lookup(s2, parked):
    entered, release = Event(), Event()
    grant = parked[0]
    calls = []
    def held(req):
        calls.append(req.method)
        entered.set()
        assert release.wait(15)
        return httpx.Response(201, json=confirmed(grant))
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(resolve, s2, parked, held)
        try:
            assert entered.wait(15)
            duplicate = resolve(s2, parked, lambda _: pytest.fail("Duplicate reached Google"))
            assert duplicate.reason == "ALREADY_CHECKING"
        finally:
            release.set()
        assert first.result(timeout=15).reason == "SESSION_VIDEO"
    assert calls == ["PUT"] and len(bookings(s2.engine)) == 2 and len(events(s2.engine)) == 1


def test_non_final_foreign_or_expired_session_never_completes_parked_job(s2, parked):
    grant, queue, lease, _, _ = parked
    with pytest.raises(ValueError, match="only a person"):
        resolve(s2, parked, lambda _: pytest.fail("Automated check reached Google"), actor="scheduler")
    assert len(bookings(s2.engine)) == 1
    other = confirmed(grant)
    other["snippet"]["channelId"] = "UC" + "b"*22
    for reply in (httpx.Response(308), httpx.Response(200, json=other), httpx.Response(404)):
        result = resolve(s2, parked, lambda _: reply)
        assert result.state in ("SESSION_INCOMPLETE", "UNKNOWN") and result.video_id is None
    assert queue.get(lease.job_id)["state"] == "PUBLISH_STATUS_UNKNOWN" and not events(s2.engine)
    assert inspect(s2.engine)[2] is None and len(bookings(s2.engine)) == 4


def test_actual_receipt_wins_while_status_read_is_in_flight(s2, parked):
    grant, queue, lease, _, _ = parked
    actual = "98765432101"
    def received(req):
        late_original(s2, parked, actual)
        return httpx.Response(200, json=confirmed(grant))
    result = resolve(s2, parked, received)
    assert (result.state, result.reason) == ("UNKNOWN", "ATTEMPT_CHANGED")
    assert inspect(s2.engine)[2] == actual and queue.get(lease.job_id)["result"]["video_id"] == actual
    assert len(bookings(s2.engine)) == 2 and not events(s2.engine)


def test_audit_failure_rolls_back_job_and_attempt_but_keeps_cost_of_actual_read(s2, parked, monkeypatch):
    grant, queue, lease, _, claim = parked
    def unavailable(conn, **kwargs):
        raise RuntimeError("fixture audit unavailable")
    with monkeypatch.context() as patch:
        patch.setattr(audit, "record", unavailable)
        with pytest.raises(RuntimeError, match="fixture audit unavailable"):
            resolve(s2, parked, lambda req: httpx.Response(200, json=confirmed(grant)))
    rows = bookings(s2.engine)
    assert rows[0] == (claim.quota_id, "videos.insert", "RESERVED", None) and rows[1][1:] == ("resumable.status", "OK", 200)
    assert len(rows) == 2 and not events(s2.engine)
    assert inspect(s2.engine)[2] is None and queue.get(lease.job_id)["state"] == "PUBLISH_STATUS_UNKNOWN"
