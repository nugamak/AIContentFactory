"""Local originals, exact account lineage, migration of existing Discovery data."""
import hashlib
import sqlite3
from contextlib import closing

import pytest
from alembic import command
from sqlalchemy import insert
from test_pipeline_ingest import (account_id, app_settings, client, engine, finalize, rows, staged_upload, source_file)
from test_pipeline_prepare import media

from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.database.base import make_engine, make_session_factory
from factory.backend.database.migrate import alembic_config, current_revision, upgrade
from factory.backend.database.models import (Artifact, DiscoveryEvent, DiscoveryProfile, DiscoveryRun,
                                               Job, PipelineRun, Source)
from factory.backend.discovery.sources import ensure_source
from factory.backend.jobs.states import ResourceClass
from factory.backend.services.config_service import seed_from_files
from factory.backend.workers.runner import Worker

URL = "https://www.instagram.com/reel/Abc_123-45/"


def test_upgrades_populated_0024_with_foreign_keys_and_backup(settings):
    settings.ensure_dirs()
    config = alembic_config(settings.db_url)
    command.upgrade(config, "0024")
    db = make_engine(settings.db_url)
    with make_session_factory(db).begin() as session:
        seed_from_files(session, settings.configs_dir)
    owner = account_id(db, "gaming")
    profile, run = new_ulid(), new_ulid()
    with db.begin() as conn:
        item = ensure_source(conn, provider="YOUTUBE", external_id="demo0000001",
                             canonical_url="https://www.youtube.com/watch?v=demo0000001", now=utcnow())
        conn.execute(insert(DiscoveryProfile).values(id=profile, account_id=owner, name="Keep", status="PAUSED",
                     provider="YOUTUBE", params={}, intent="CLIP_SOURCE"))
        conn.execute(insert(DiscoveryRun).values(id=run, profile_id=profile, account_id=owner, intent="CLIP_SOURCE",
                     provider="YOUTUBE", trigger="MANUAL", requested_by="ui", profile_version=1, params={},
                     params_sha256="b"*64, data_origin="FIXTURE", state="COMPLETED"))
        conn.execute(insert(DiscoveryEvent).values(run_id=run, account_id=owner, source_id=item.id, intent="CLIP_SOURCE",
                     status="KEPT", matched_queries=["original"], first_query_index=0, page_index=0, position=1))
    db.dispose()
    backup = upgrade(settings.db_url, settings.db_path, settings.backups_dir)
    assert backup and current_revision(settings.db_url) == "0025"
    with closing(sqlite3.connect(backup)) as before, closing(sqlite3.connect(settings.db_path)) as after:
        assert before.execute("SELECT version_num FROM alembic_version").fetchone() == ("0024",)
        for table in ("sources", "discovery_profiles", "discovery_runs", "discovery_events"):
            q = f"SELECT * FROM {table}"
            assert before.execute(q).fetchall() == after.execute(q).fetchall() != []
        assert after.execute("PRAGMA foreign_key_check").fetchall() == []
        with pytest.raises(sqlite3.IntegrityError):
            after.execute("UPDATE sources SET provider='UNSUPPORTED'")
    command.downgrade(config, "0024")
    assert current_revision(settings.db_url) == "0024"


def test_replay_cross_account_and_actual_prepare(client, engine, app_settings, media):
    data = (media / "plain.mp4").read_bytes()
    uid = staged_upload(client, data, name="Оригинал 1.mp4")
    first = finalize(client, uid, instagram_url=URL)
    assert first.status_code == 201, first.text
    repeated = finalize(client, uid, instagram_url="https://instagram.com/p/Abc_123-45")
    assert repeated.json()["id"] == first.json()["id"] and repeated.json()["replayed"]
    assert finalize(client, uid, instagram_url=URL.replace("Abc", "ABC")).status_code == 409
    duplicate = staged_upload(client, data)
    assert finalize(client, duplicate, instagram_url=URL).status_code == 409
    assert len(rows(engine, Job, Job.stage == "s1.prepare")) == 1
    assert len(rows(engine, PipelineRun)) == len(rows(engine, Artifact)) == len(rows(engine, DiscoveryEvent)) == 1
    original, = rows(engine, Artifact)
    assert source_file(app_settings, engine, uid).read_bytes() == data
    assert original["sha256"] == hashlib.sha256(data).hexdigest()
    run = original["producer"]["discovery_run_id"]
    detail = "/api/accounts/{}/discovery/runs/" + run
    assert client.get(detail.format("food")).status_code == 404
    body = client.get(detail.format("gaming")).json()
    assert body["run"]["data_origin"] == "LOCAL_IMPORT"
    assert body["run"]["local_pipeline_id"] == first.json()["id"]
    assert body["results"]["kept"][0]["source"]["rights"]["status"] == "UNKNOWN"
    assert Worker(app_settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0
    assert rows(engine, Job, Job.stage == "s1.prepare")[0]["state"] == "COMPLETED"
    assert len(rows(engine, Job, Job.stage == "s1.transcribe")) == 1
    other = staged_upload(client, data, slug="food")
    response = finalize(client, other, slug="food", instagram_url=URL)
    assert response.status_code == 201, response.text
    source, = rows(engine, Source)
    assert source["external_id"] == "Abc_123-45" and source["rights_status"] == "UNKNOWN"
    assert len(rows(engine, DiscoveryEvent)) == len(rows(engine, DiscoveryProfile)) == 2
    for slug in ("food", "gaming"):
        owner = account_id(engine, slug)
        event, = rows(engine, DiscoveryEvent, DiscoveryEvent.account_id == owner)
        art, = rows(engine, Artifact, Artifact.account_id == owner, Artifact.artifact_class == "SOURCE_LOCAL")
        assert event["source_id"] == source["id"] == art["producer"]["source_id"]
        assert event["run_id"] == art["producer"]["discovery_run_id"]
    with pytest.raises(RuntimeError, match="Instagram provenance"):
        command.downgrade(alembic_config(app_settings.db_url), "0024")


def test_declared_link_does_not_replace_permission(client, engine):
    uid = staged_upload(client)
    for url in (URL + "?secret=fixture", URL.replace(".com", ".com.example"), "file:///test", URL + "more"):
        assert finalize(client, uid, instagram_url=url).status_code == 422
    assert finalize(client, uid, rights={"class": "UNKNOWN"}, instagram_url=URL).status_code == 422
    assert not rows(engine, Source) and not rows(engine, DiscoveryEvent) and not rows(engine, Job)
