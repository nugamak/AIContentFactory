from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text

from factory.backend.config.enums import ConfigLevel, OverrideScope
from factory.backend.config.enums import DiscoveryMode
from factory.backend.database.base import make_engine
from factory.backend.database.migrate import backup_sqlite, current_revision, head_revision, upgrade
from factory.backend.database.models import Account, AuditLog, ConfigSnapshot, ConfigVersion, FeatureFlag
from factory.backend.services.config_service import (
    add_version,
    create_override,
    freeze_snapshot,
    resolve_for_account,
    seed_from_files,
)


def test_migration_reaches_head_with_pragmas(migrated):
    assert current_revision(migrated.db_url) == head_revision(migrated.db_url)
    engine = make_engine(migrated.db_url)
    with engine.connect() as conn:
        assert conn.execute(text("PRAGMA journal_mode")).scalar().lower() == "wal"
        assert conn.execute(text("PRAGMA busy_timeout")).scalar() == 5000
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
    engine.dispose()


def test_upgrade_backs_up_existing_database_only_when_needed(migrated):
    # Already at head: no backup.
    assert upgrade(migrated.db_url, migrated.db_path, migrated.backups_dir) is None


def test_same_second_migration_backups_retain_each_database(tmp_path, monkeypatch):
    monkeypatch.setattr("factory.backend.core.ids.utcnow", lambda: datetime(2026, 11, 23, tzinfo=UTC))
    backups = tmp_path / "backups"
    sources = [tmp_path / name for name in ("before.db", "after.db", "parallel.db")]
    for index, path in enumerate(sources):
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE marker (value INTEGER)")
            db.execute("INSERT INTO marker VALUES (?)", (index,))

    first = backup_sqlite(sources[0], backups, "pre-upgrade")
    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(backup_sqlite, src, backups, "pre-upgrade") for src in sources[1:]]
        copies = [first, *(f.result(timeout=10) for f in futures)]
    assert len(set(copies)) == 3
    for index, copy in enumerate(copies):
        assert copy and copy.is_file() and copy.parent == backups
        with closing(sqlite3.connect(copy.as_uri() + "?mode=ro", uri=True)) as db:
            assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            assert db.execute("SELECT value FROM marker").fetchone() == (index,)


def test_invalid_sqlite_backup_preserves_the_previous_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr("factory.backend.core.ids.utcnow", lambda: datetime(2026, 11, 23, tzinfo=UTC))
    backups = tmp_path / "backups"
    source = tmp_path / "source.db"
    with closing(sqlite3.connect(source)) as db, db:
        db.execute("CREATE TABLE retained (value INTEGER)")
    retained = backup_sqlite(source, backups, "pre-upgrade")
    assert retained is not None
    saved = retained.read_bytes()
    invalid = tmp_path / "invalid.db"
    invalid.write_bytes(b"this is a synthetic invalid SQLite file" * 50)
    with pytest.raises(sqlite3.DatabaseError):
        backup_sqlite(invalid, backups, "pre-upgrade")
    assert list(backups.iterdir()) == [retained]
    assert retained.read_bytes() == saved


def test_seed_is_idempotent(session_factory, migrated):
    with session_factory.begin() as session:
        first = seed_from_files(session, migrated.configs_dir)
    with session_factory.begin() as session:
        second = seed_from_files(session, migrated.configs_dir)
    assert set(first.accounts_created) == {"gaming", "food"}
    assert second.accounts_created == []
    assert second.versions_added == 0
    with session_factory() as session:
        assert session.scalar(select(FeatureFlag).where(FeatureFlag.name == "tracker_v2")).enabled is False


def test_an_account_slug_cannot_be_changed(session_factory, migrated):
    """The slug is the account's URL key (spec §7), so renaming changes the name only."""
    with session_factory.begin() as session:
        seed_from_files(session, migrated.configs_dir)
    with session_factory.begin() as session:
        account = session.scalars(select(Account).where(Account.slug == "gaming")).one()
        with pytest.raises(ValueError, match="immutable"):
            account.slug = "gaming-2"
        account.name = "Gaming Renamed"                      # the display name is free to change
        account.slug = "gaming"                              # writing the same slug is not a change
    with session_factory() as session:
        renamed = session.scalars(select(Account).where(Account.slug == "gaming")).one()
        assert renamed.name == "Gaming Renamed"


def test_gaming_resolves_to_auto_discovery(session_factory, migrated):
    with session_factory.begin() as session:
        seed_from_files(session, migrated.configs_dir)
    with session_factory() as session:
        _account, resolved = resolve_for_account(session, "gaming")
    assert resolved.config.discovery.mode is DiscoveryMode.AUTO_DISCOVERY
    assert resolved.config.discovery.optional_topic is None
    assert [s["level"] for s in resolved.sources] == ["GLOBAL", "ACCOUNT"]


def test_snapshot_does_not_change_when_account_is_edited(session_factory, migrated):
    with session_factory.begin() as session:
        seed_from_files(session, migrated.configs_dir)
        account, resolved = resolve_for_account(session, "gaming")
        snapshot = freeze_snapshot(session, account, resolved)
        snapshot_id, frozen_target = snapshot.id, snapshot.config["account"]["daily_target"]

    with session_factory.begin() as session:
        account = session.scalar(select(Account).where(Account.slug == "gaming"))
        latest = session.scalar(
            select(ConfigVersion).where(ConfigVersion.entity_id == account.id).order_by(ConfigVersion.version.desc())
        )
        edited = {**latest.payload, "account": {**latest.payload["account"], "daily_target": 9}}
        row = add_version(session, ConfigLevel.ACCOUNT, account.id, edited)
        assert row.version == latest.version + 1

    with session_factory() as session:
        snapshot = session.get(ConfigSnapshot, snapshot_id)
        assert snapshot.config["account"]["daily_target"] == frozen_target
        _a, resolved_now = resolve_for_account(session, "gaming")
        assert resolved_now.config.account.daily_target == 9
        assert session.scalar(select(AuditLog).where(AuditLog.action == "config.version.add")) is not None


def test_identical_snapshots_are_stored_once(session_factory, migrated):
    with session_factory.begin() as session:
        seed_from_files(session, migrated.configs_dir)
        account, resolved = resolve_for_account(session, "food")
        first = freeze_snapshot(session, account, resolved)
        second = freeze_snapshot(session, account, resolved)
        assert first.id == second.id


def test_topic_override_24h_expires(session_factory, migrated):
    now = datetime(2026, 9, 29, 12, 0, tzinfo=UTC)
    with session_factory.begin() as session:
        seed_from_files(session, migrated.configs_dir)
        account = session.scalar(select(Account).where(Account.slug == "gaming"))
        create_override(session, account, scope=OverrideScope.HOURS_24, topic="GTA 6",
                        original_instruction="Find recent GTA 6 streams with funny moments.", now=now)
    with session_factory() as session:
        _a, during = resolve_for_account(session, "gaming", now=now + timedelta(hours=1))
        _a, after = resolve_for_account(session, "gaming", now=now + timedelta(hours=25))
    assert during.config.discovery.optional_topic == "GTA 6"
    assert during.config.discovery.mode is DiscoveryMode.SPECIFIC_TOPIC
    assert after.config.discovery.mode is DiscoveryMode.AUTO_DISCOVERY


def test_naive_datetimes_are_rejected(session_factory):
    with pytest.raises(Exception, match="naive"):
        with session_factory.begin() as session:
            session.add(Account(slug="x", name="X", created_at=datetime(2026, 1, 1), updated_at=datetime(2026, 1, 1)))


def test_reseeding_an_unchanged_file_keeps_ui_edits(session_factory, migrated):
    with session_factory.begin() as session:
        seed_from_files(session, migrated.configs_dir)
        account = session.scalar(select(Account).where(Account.slug == "gaming"))
        latest = session.scalar(
            select(ConfigVersion).where(ConfigVersion.entity_id == account.id).order_by(ConfigVersion.version.desc())
        )
        edited = {**latest.payload, "discovery": {**latest.payload["discovery"], "freshness_days": 3}}
        add_version(session, ConfigLevel.ACCOUNT, account.id, edited, source="ui")
    with session_factory.begin() as session:
        report = seed_from_files(session, migrated.configs_dir)
        assert report.versions_added == 0
    with session_factory() as session:
        _a, resolved = resolve_for_account(session, "gaming")
    assert resolved.config.discovery.freshness_days == 3
