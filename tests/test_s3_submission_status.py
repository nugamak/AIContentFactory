"""The operator can read historical upload evidence without triggering another operation."""
import pytest
from sqlalchemy import select, update

from factory.backend.database.models import AuditLog, PublicationAttempt, QuotaLedgerEntry
from factory.backend.jobs.retry import PermanentJobError
from factory.backend.jobs.states import ResourceClass
from factory.backend.jobs.queue import JobQueue
from factory.backend.services import publication_attempts as attempts
from master_helpers import UI
from test_s3_publication_attempts import A, approved, book_fixture, counts, leased, media, prepared, prepare_env, s2, scenario
from test_s3_publication_readiness import set_rights


def test_status_separates_current_preparation_from_original_attempt_and_stays_read_only(s2, prepared, scenario):
    api, path, args = scenario
    receipt, grant = prepared
    url = path + "/submission"
    before = counts(s2.engine)
    initial = api.get(url)
    assert initial.status_code == 200 and initial.headers["cache-control"] == "no-store"
    expected = {"publication_id": receipt["id"], "prepared_generation": 1, "attempt": None}
    assert initial.json() == expected and counts(s2.engine) == before
    queue = JobQueue(s2.engine)
    lease = leased(queue, receipt, grant)
    claim = attempts.claim_submission(s2.engine, s2.paths, lease.job_id, lease.token, grant, reserve_in=book_fixture(s2.account))
    expected["attempt"] = {"state": "SUBMITTING", "generation": 1, "artifact_id": receipt["artifact_id"],
                           "channel_id": A, "sha256": receipt["sha256"], "video_id": None}
    assert api.get(url).json() == expected
    assert queue.release_owned_by(lease.worker_uuid, reason="offline fixture") == [lease.job_id]
    jobs = api.get("/api/queue/jobs", params={"account": "gaming"}).json()["jobs"]
    original = next(job for job in jobs if job["id"] == lease.job_id)
    assert original["pipeline_step"] == "publish" and original["state"] == "PUBLISH_STATUS_UNKNOWN"
    expected["attempt"]["state"] = "PUBLISH_STATUS_UNKNOWN"
    assert api.get(url).json() == expected
    set_rights(s2, "LICENSED", "Fixture permission", "Fixture reference")
    updated = api.put(path, headers=UI, json={**args, "rights_version": 2, "expected_generation": 1})
    assert updated.status_code == 200 and updated.json()["generation"] == 2
    expected["prepared_generation"] = 2
    assert api.get(url).json() == expected
    set_rights(s2, "UNKNOWN", None, None)

    def settle(conn, ticket):
        conn.execute(update(QuotaLedgerEntry).where(QuotaLedgerEntry.id == ticket.id)
                     .values(outcome=ticket.outcome, http_status=ticket.http_status))

    vid = "abcdefghijk"
    body = {"kind": "youtube#video", "id": vid, "snippet": {"channelId": A}, "status": {"uploadStatus": "uploaded"}}
    attempts.record_accepted_response(s2.engine, s2.account, receipt["id"], claim.quota_id, http_status=201,
                                      video=body, settle_in=settle)
    expected["attempt"].update(state="UPLOAD_ACCEPTED", video_id=vid)
    before = counts(s2.engine)
    with s2.engine.connect() as conn:
        audit_ids = conn.scalars(select(AuditLog.id).order_by(AuditLog.id)).all()
    for _ in range(2):
        result = api.get(url)
        assert result.json() == expected and result.headers["cache-control"] == "no-store"
    assert counts(s2.engine) == before
    with s2.engine.connect() as conn:
        assert conn.scalars(select(AuditLog.id).order_by(AuditLog.id)).all() == audit_ids


def test_other_account_and_unprepared_or_mismatched_edit_do_not_expose_evidence(scenario):
    api, path, args = scenario
    assert api.get(path + "/submission").json()["detail"]["code"] == "PUBLICATION_NOT_FOUND"
    assert api.put(path, headers=UI, json=args).status_code == 200
    parts = path.split("/")
    for different in (path.replace("/gaming/", "/food/"), path.replace(parts[-3], "0" * 26),
                      path.replace(parts[-1], "0" * 26)):
        response = api.get(different + "/submission")
        assert response.status_code == 404 and response.json()["detail"]["code"] == "PUBLICATION_NOT_FOUND"


@pytest.mark.parametrize("action", ["complete", "defer", "cancel"])
@pytest.mark.parametrize("acknowledged", [False, True])
def test_ending_local_work_uses_durable_upload_evidence(s2, scenario, prepared, action, acknowledged):
    api, _, _ = scenario
    receipt, grant = prepared
    queue = JobQueue(s2.engine)
    lease = leased(queue, receipt, grant)
    claim = attempts.claim_submission(s2.engine, s2.paths, lease.job_id, lease.token, grant,
                                      reserve_in=book_fixture(s2.account))
    video_id = "abcdefghijk"
    if acknowledged:
        def settle(conn, ticket):
            conn.execute(update(QuotaLedgerEntry).where(QuotaLedgerEntry.id == ticket.id)
                         .values(outcome=ticket.outcome, http_status=ticket.http_status))
        video = {"kind": "youtube#video", "id": video_id, "snippet": {"channelId": A},
                 "status": {"uploadStatus": "uploaded", "privacyStatus": "private"}}
        attempts.record_accepted_response(s2.engine, s2.account, receipt["id"], claim.quota_id,
                                          http_status=201, video=video, settle_in=settle)
    before = counts(s2.engine)
    state = "COMPLETED" if acknowledged else "PUBLISH_STATUS_UNKNOWN"
    if action == "complete":
        queue.complete(lease, {"state": "UPLOAD_ACCEPTED", "publication_id": receipt["id"], "video_id": "XXXXXXXXXXX"})
    elif action == "defer":
        queue.defer(lease, 0, reason="fixture resource unavailable")
    else:
        result = api.post(f"/api/queue/jobs/{lease.job_id}/cancel", headers=UI)
        assert result.status_code == 200
        assert result.json() == {"cancelled": False, "job": state}
    row = queue.get(lease.job_id)
    assert row["state"] == state and row["lease_token"] is None and row["attempts"] == 1
    assert row["result"] == ({"publication_id": receipt["id"], "video_id": video_id, "state": "UPLOAD_ACCEPTED"}
                             if acknowledged else None)
    assert queue.lease("replacement", ResourceClass.PUB) is None
    assert counts(s2.engine) == before
    with s2.engine.connect() as conn:
        recorded = conn.execute(select(PublicationAttempt.state, PublicationAttempt.video_id)).one()
    assert recorded == (("UPLOAD_ACCEPTED", video_id) if acknowledged else ("PUBLISH_STATUS_UNKNOWN", None))


def test_upload_job_cannot_complete_from_handler_payload_without_a_claim(s2, prepared):
    receipt, grant = prepared
    queue = JobQueue(s2.engine)
    lease = leased(queue, receipt, grant)
    before = counts(s2.engine)
    with pytest.raises(PermanentJobError, match="recorded submission"):
        queue.complete(lease, {"state": "UPLOAD_ACCEPTED", "publication_id": receipt["id"], "video_id": "abcdefghijk"})
    assert queue.get(lease.job_id)["state"] == "RUNNING"
    queue.defer(lease, 0, reason="resource unavailable before submission")
    assert queue.get(lease.job_id)["state"] == "WAITING_RESOURCE"
    assert queue.cancel(lease.job_id)
    assert queue.get(lease.job_id)["state"] == "CANCELLED"
    assert counts(s2.engine) == before
