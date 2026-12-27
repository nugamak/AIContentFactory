"""Queue read projections for a failed first GET, before any provider polling floor exists."""
from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

from factory.backend.creative import muse
from factory.backend.database.models import Job
from factory.backend.services import studio_muse
from test_studio_muse import UI, execute, ok, prepare, studio


@pytest.mark.parametrize("event", ["status", "content"])
def test_first_interrupted_get_survives_reopen_without_authorizing_create(studio, migrated, monkeypatch, event):
    api, db = studio
    url, body, job = prepare(api, "normal")
    simulator = muse.simulator

    def broken(ctx, tools, inputs, record):
        wire = simulator(ctx, tools, inputs, record)

        def handle(request):
            step = "content" if request.url.path.endswith("/content") else "status"
            if request.method == "GET" and step == event:
                assert record(event, request.url.path.split("/")[3])
                raise httpx.ReadError("synthetic read interruption", request=request)
            return wire.handle_request(request)

        return httpx.MockTransport(handle)

    with monkeypatch.context() as patch:
        patch.setattr(muse, "simulator", broken)
        execute(migrated, db, job)

    with db.connect() as conn:
        row = conn.execute(select(Job.result, Job.next_attempt_at, Job.attempts).where(Job.id == job)).one()
        assert row.attempts == 1 and not (row.result or {}).get("poll_deadline")
    db.dispose()
    now = row.next_attempt_at - timedelta(seconds=1)
    monkeypatch.setattr(studio_muse, "utcnow", lambda: now)
    data = ok(api.get(url))
    assert data["state"] == "RETRY_SCHEDULED" and data["phase"] == "POLLING"
    assert data["operation_id"] and data["recheck"] is None
    assert data["poll_wait"]["reason"] == "READ_FAILED" and data["poll_wait"]["timing"] == "SCHEDULED"
    assert data["poll_wait"]["deadline_at"] is None
    assert datetime.fromisoformat(data["poll_wait"]["next_poll_at"]) == row.next_attempt_at
    assert "synthetic" not in repr(data)
    assert data["counts"] == dict(create=1, status=1, content=int(event == "content"))
    now = row.next_attempt_at + timedelta(seconds=1)
    assert ok(api.get(url))["poll_wait"]["timing"] == "DUE"
    assert ok(api.post(url+"/run", headers=UI, json=body))["job_id"] == job
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    assert ok(api.get(url))["counts"] == data["counts"]
    execute(migrated, db, job)
    after = ok(api.get(url))
    assert after["operation_id"] == data["operation_id"] and after["phase"] == "MASTER"
    assert after["counts"] == dict(create=1, status=2, content=1 + int(event == "content"))
    assert after["poll_wait"] is None and after["review"]
