"""Fresh processes must preserve a sent intent, and migrations must preserve its evidence."""
from contextlib import closing
from datetime import timedelta
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest
from alembic import command
from sqlalchemy import update

from factory.backend.database.base import write_transaction
from factory.backend.database.migrate import alembic_config
from factory.backend.database.models import Job
from test_social_hub import actor_overview, baseline, body, destination, env, schedule


def test_abrupt_worker_exit_and_second_process_recovery_never_resubmits(env):
    plan = body(env, destination(env))
    job_id, = schedule(env, plan)
    worker = """
import os, sys
from pathlib import Path
from factory.backend.database.base import make_engine
from factory.backend.jobs.queue import JobQueue
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.services.social_hub import run_now

mode, url, media, account, job = sys.argv[1:]
engine = make_engine(url)
def dispatch(*args, **kwargs):
    os._exit(23 if mode == 'first' else 70)
if mode == 'recover':
    assert JobQueue(engine).reclaim_expired() == [job]
result = run_now(engine, MediaPaths(Path(media)), account, job, adapter=dispatch)
assert result['state'] == 'PUBLISH_STATUS_UNKNOWN' and result['post_id'] is None
"""
    def launch(mode):
        return subprocess.run(
            [sys.executable, "-B", "-c", worker, mode, env.settings.db_url,
             str(env.settings.media_dir), env.account, job_id],
            cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=120,
        )

    interrupted = launch("first")
    assert interrupted.returncode == 23, interrupted.stderr
    saved, = actor_overview(env)["jobs"]
    assert [event["kind"] for event in saved["events"]] == ["SCHEDULED", "SUBMITTING"]
    with write_transaction(env.engine) as conn:
        conn.execute(update(Job).where(Job.id == job_id).values(lease_expires_at=env.now - timedelta(minutes=1)))
    recovered = launch("recover")
    assert recovered.returncode == 0, recovered.stderr
    assert schedule(env, plan) == [job_id]
    saved, = actor_overview(env)["jobs"]
    assert saved["state"] == "PUBLISH_STATUS_UNKNOWN"
    assert [event["kind"] for event in saved["events"]] == ["SCHEDULED", "SUBMITTING", "UNKNOWN"]


def _review_schema(db):
    from test_migration_0008 import items_of_ddl

    return {table: items_of_ddl(db.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()[0]) for table in ("content_items", "edit_document_versions")}


def test_completed_batch_history_survives_refused_downgrade(settings):
    settings.ensure_dirs()
    cfg = alembic_config(settings.db_url)
    command.upgrade(cfg, "0018")
    with closing(sqlite3.connect(settings.db_path)) as db:
        db.execute("CREATE TABLE upgrade_fixture (original TEXT NOT NULL)")
        db.execute("INSERT INTO upgrade_fixture VALUES ('Wave A')")
        db.commit()
    command.upgrade(cfg, "0021")
    with closing(sqlite3.connect(settings.db_path)) as db:
        schema_21 = _review_schema(db)
    command.upgrade(cfg, "head")
    with closing(sqlite3.connect(settings.db_path)) as db:
        db.execute("INSERT INTO social_batch_previews VALUES (?, '2026-11-27', '2026-11-26')", ("a" * 64,))
        db.commit()
    with pytest.raises(RuntimeError, match="confirmation records"):
        command.downgrade(cfg, "0020")
    with closing(sqlite3.connect(settings.db_path)) as db:
        assert db.execute("SELECT * FROM upgrade_fixture").fetchone() == ("Wave A",)
        assert db.execute("SELECT digest, expires_at, submitted_at FROM social_batch_previews").fetchall() == [
            ("a" * 64, "2026-11-27", "2026-11-26")
        ]
        # SQLite commits each revision separately. 0021 refuses before its first DDL.
        assert db.execute("SELECT version_num FROM alembic_version").fetchone() == ("0021",)
        assert _review_schema(db) == schema_21
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
