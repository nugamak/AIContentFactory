"""S3-B: offline account destinations, independent of the approval and publication lifecycles."""

import socket
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier

import pytest
from alembic import command
from tests.loopback_client import TestClient
from sqlalchemy import select

from factory.backend.api.app import create_app
from factory.backend.database.base import make_engine, make_session_factory
from factory.backend.database.migrate import alembic_config, backup_sqlite, current_revision, head_revision
from factory.backend.database.models import AuditLog, Publication
from factory.backend.services import youtube_channels
from factory.backend.services.config_service import seed_from_files

UI = {"X-Factory-Request": "1"}
A = "UC" + "a" * 22
B = "UC" + "b" * 22
GAMING = "/api/accounts/gaming/youtube-channels"
FOOD = "/api/accounts/food/youtube-channels"


def seed(settings):
    engine = make_engine(settings.db_url)
    try:
        with make_session_factory(engine).begin() as session:
            seed_from_files(session, settings.configs_dir)
    finally:
        engine.dispose()


def test_concurrent_saves_and_selections_have_one_identity_and_one_selection(migrated):
    seed(migrated)
    engine = make_engine(migrated.db_url)
    try:
        def race(inputs, operation):
            barrier = Barrier(len(inputs), timeout=10)

            def invoke(value):
                barrier.wait()
                return operation(engine, "gaming", value)

            with ThreadPoolExecutor(max_workers=len(inputs)) as pool:
                return list(pool.map(invoke, inputs))

        saved = race([A, B, A, B], youtube_channels.save_channel)
        assert saved[0] == saved[2] and saved[1] == saved[3]
        assert len({row["id"] for row in saved}) == 2
        each = saved[:2]
        assert sum(row["selected"] for row in each) == 1
        chosen = race([row["id"] for row in each], youtube_channels.select_channel)
        assert all(x["selected"] for x in chosen)
        rows = youtube_channels.list_channels(engine, "gaming")["channels"]
        assert len(rows) == 2 and sum(x["selected"] for x in rows) == 1
        with engine.connect() as conn:
            assert len(conn.execute(select(AuditLog.id).where(AuditLog.action == "youtube.channel.add")).all()) == 2
    finally:
        engine.dispose()


def test_selection_is_durable_scoped_and_does_not_contact_providers(migrated, monkeypatch):
    seed(migrated)
    outbound = []
    connect = socket.socket.connect

    def local_only(sock, address):
        # Windows asyncio implements its internal socketpair over loopback.
        if sock.family in (socket.AF_INET, socket.AF_INET6) and address[0] not in ("127.0.0.1", "::1"):
            outbound.append(address)
            raise AssertionError("Channel registration must stay offline")
        return connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", local_only)
    with TestClient(create_app(migrated)) as api:
        assert api.get(GAMING).json() == {"channels": []}
        assert api.post(GAMING, json={"channel_id": A}).status_code == 403
        for value in ("@example", "https://example.invalid/channel/" + A, A[:-1], A + "x", A[:-1] + "/"):
            assert api.post(GAMING, json={"channel_id": value}, headers=UI).status_code == 422
        first = api.post(GAMING, json={"channel_id": A}, headers=UI).json()
        second = api.post(GAMING, json={"channel_id": B}, headers=UI).json()
        assert first["selected"] and not second["selected"]
        assert first["authorization"] == second["authorization"] == "AUTH_REQUIRED"
        assert api.get(FOOD + "/" + first["id"]).status_code == 404
        assert api.get("/api/accounts/missing/youtube-channels").status_code == 404
        other = api.post(FOOD, json={"channel_id": A}, headers=UI).json()
        assert other["id"] != first["id"] and other["selected"]
        assert api.put(FOOD + "/" + first["id"] + "/selection", headers=UI).status_code == 404
        assert api.get(FOOD).json() == {"channels": [other]}
        select_url = GAMING + "/" + second["id"] + "/selection"
        assert api.put(select_url).status_code == 403
        for _ in range(2):
            assert api.put(select_url, headers=UI).json() == {**second, "selected": True}
        assert api.post(GAMING, json={"channel_id": A}, headers=UI).json() == {**first, "selected": False}

    with TestClient(create_app(migrated)) as fresh_app:
        saved = fresh_app.get(GAMING).json()["channels"]
        assert {row["id"] for row in saved} == {first["id"], second["id"]}
        assert [r["channel_id"] for r in saved if r["selected"]] == [B]
        assert fresh_app.get(FOOD).json() == {"channels": [other]}
    assert outbound == []


def test_0009_upgrades_a_populated_copy_preserving_every_existing_row(settings, tmp_path):
    settings.ensure_dirs()
    command.upgrade(alembic_config(settings.db_url), "0008")
    seed(settings)
    copy = backup_sqlite(settings.db_path, tmp_path / "copies", "0008")
    copy_url = f"sqlite:///{copy.as_posix()}"

    def snapshot(path):
        with closing(sqlite3.connect(path)) as db:
            tables = [name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
                      if name not in {"alembic_version", "platform_connections"}]
            return {t: db.execute(f'SELECT * FROM "{t}" ORDER BY rowid').fetchall() for t in tables}

    before = snapshot(settings.db_path)
    assert len(before["accounts"]) == 2 and before["config_versions"]
    command.upgrade(alembic_config(copy_url), "0009")
    assert current_revision(copy_url) == "0009"
    assert current_revision(settings.db_url) == "0008"
    assert snapshot(copy) == before
    with closing(sqlite3.connect(copy)) as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT * FROM platform_connections").fetchall() == []


def test_clean_upgrade_and_downgrade_preserves_registered_destinations(migrated):
    assert current_revision(migrated.db_url) == head_revision(migrated.db_url) == "0026"
    seed(migrated)
    engine = make_engine(migrated.db_url)
    try:
        channel = youtube_channels.save_channel(engine, "gaming", A)
        with engine.connect() as conn:
            assert conn.execute(select(Publication.id)).all() == []
        with pytest.raises(RuntimeError, match="saved platform connections"):
            command.downgrade(alembic_config(migrated.db_url), "0008")
        assert youtube_channels.read_channel(engine, "gaming", channel["id"]) == channel
    finally:
        engine.dispose()
