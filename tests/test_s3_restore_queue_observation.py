"""An uncertain original job keeps its local observation when only its database is restored."""
import shutil

import httpx
from tests.loopback_client import TestClient

from factory.backend.api.app import create_app
from factory.backend.database.base import make_engine
from factory.backend.database.migrate import backup_sqlite
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.states import ResourceClass
from test_s3_bound_upload_sessions import FAKE_BEARER, URI, location
from test_s3_playlist_observation import approved, marked_attempt, media, observe, prepare_env, prepared, s2, scenario
from test_s3_session_resolution import REMOTE_VIDEO, bookings, confirmed, events


def test_restored_queue_displays_observation_without_credentials_or_another_upload(s2, marked_attempt, tmp_path):
    attempt = marked_attempt
    attempt.sessions.capture(attempt.grant, attempt.claim, attempt.lease.token, location())
    seen = observe(s2, attempt, lambda _: httpx.Response(200, json=confirmed(attempt.grant)))
    assert seen.video_id == REMOTE_VIDEO
    before = bookings(s2.engine)
    backup = backup_sqlite(s2.settings.db_path, tmp_path / "snapshots", "observed")
    assert backup is not None
    saved_bytes = backup.read_bytes()
    assert URI.encode() not in saved_bytes and FAKE_BEARER.encode() not in saved_bytes

    restored = s2.settings.model_copy(update={"data_dir": tmp_path / "restored"})
    restored.ensure_dirs()
    shutil.copyfile(backup, restored.db_path)
    with TestClient(create_app(restored)) as api:
        for account in ("gaming", "food", "gaming"):
            response = api.get("/api/queue/jobs", params={"account": account})
            assert response.status_code == 200
            jobs = [job for job in response.json()["jobs"] if job["id"] == attempt.lease.job_id]
            if account == "food":
                assert jobs == []
                continue
            job, = jobs
            assert job["state"] == "PUBLISH_STATUS_UNKNOWN" and job["result"] is None
            assert job["upload_observation"] == {"outcome": "VIDEO_CONFIRMED", "video_id": REMOTE_VIDEO}
    engine = make_engine(restored.db_url)
    try:
        assert JobQueue(engine).lease("restored-worker", ResourceClass.PUB) is None
        assert bookings(engine) == before and events(engine) == []
        with engine.connect() as conn:
            assert conn.exec_driver_sql("PRAGMA foreign_key_check").all() == []
            assert conn.exec_driver_sql("PRAGMA integrity_check").scalar_one() == "ok"
    finally:
        engine.dispose()
