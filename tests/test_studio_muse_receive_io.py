"""A partial MP4 is not a delivery. Keep its temporary path out of job errors."""
import errno
from pathlib import Path

import pytest
from sqlalchemy import select

from factory.backend.creative import muse
from factory.backend.database.models import Artifact, Job
from test_muse_delivery import signal
from test_studio_muse import UI, execute, ok, studio
from test_studio_muse_failure import ledger
from test_studio_muse_recheck import expire
from test_studio_server_model import ORIGIN, offline_only
from test_studio_server_outcomes import start


@pytest.mark.parametrize("manual,error", [(False, errno.ENOSPC), (True, errno.EIO), (False, errno.ETIMEDOUT)])
def test_partial_receive_error_preserves_retry_policy(studio, migrated, signal, monkeypatch, manual, error):
    api, db = studio
    data = signal[1].read_bytes()
    monkeypatch.setattr(muse, "_sample", lambda *_: data)
    if manual:
        url, job, payload, _ = expire(studio, migrated, monkeypatch, [("status", 503, "15")])
        pin = {k: payload[k] for k in ("sha256", "confirmed")}
        ok(api.post(url + "/recheck", headers=UI, json=payload))
    else:
        url, pin, job = start(api, ORIGIN)

    original, partial = muse.NamedTemporaryFile, []

    def interrupted(**kwargs):
        temp = original(**kwargs)

        def write(raw):
            assert raw == data
            temp.file.write(raw[:len(raw) // 2])
            temp.file.flush()
            partial.append(Path(temp.name))
            raise OSError(error, "private write detail", temp.name)

        temp.write = write
        return temp

    monkeypatch.setattr(muse, "NamedTemporaryFile", interrupted)
    execute(migrated, db, job)
    db.dispose()
    assert len(partial) == 1 and not partial[0].exists()
    view = ok(api.get(url))
    transient = error == errno.ETIMEDOUT
    assert view["state"] == ("RETRY_SCHEDULED" if transient else "FAILED")
    assert view["counts"] == dict(create=1, status=2 if manual else 1, content=1)
    assert not view["review"] and not view["recheck"]
    row, = ok(api.get("/api/queue/jobs", params={"job_id": job}))["jobs"]
    assert row["last_error"] is None and row["result"] is None
    call = ledger(db, job)
    assert call.provider_meta["id"] == view["operation_id"] and call.output_sha256 is None and not call.success
    assert ok(api.post(url + "/run", headers=UI, json=pin))["job_id"] == job
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    if manual:
        assert api.post(url + "/recheck", headers=UI, json=payload).status_code == 409
    assert ok(api.get(url)) == view
    with db.connect() as conn:
        assert not conn.scalar(select(Artifact.id))
        message, result = conn.execute(select(Job.last_error, Job.result).where(Job.id == job)).one()
    assert "local_probe" not in (result or {})
    expected = "TransientJobError" if transient else "PermanentJobError"
    assert message == f"{expected}: MUSE_RECEIVE_IO"
