from collections import Counter
from contextlib import closing
import re
import sqlite3

import pytest
from alembic import command

from factory.backend.database.migrate import alembic_config
from test_migration_0008 import db, prepare_env  # noqa: F401 - shared populated Review fixture


def _unique_pairs(conn):
    return {tuple(row[2] for row in conn.execute("SELECT * FROM pragma_index_info(?)", (idx[1],)))
            for idx in conn.execute("PRAGMA index_list(social_daily_entries)") if idx[2]}


def test_daily_constraint_names_keep_data_and_both_physical_keys(db):
    settings, engine, account, run, _ = db
    engine.dispose()
    cfg = alembic_config(settings.db_url)
    command.downgrade(cfg, "0022")
    insert = """INSERT INTO social_daily_entries
        (id,account_id,day,run_id,profile_version,plan_id,plan_version,plan_sha256,scheduled_at,brief)
        VALUES (?,?,?,?,1,'plan',1,'digest','2026-12-02','{}')"""
    saved = ("entry", account, "2026-12-02", run)
    with closing(sqlite3.connect(settings.db_path)) as conn:
        conn.execute(insert, saved)
        conn.commit()
        original = _unique_pairs(conn)
    assert {("account_id", "day"), ("account_id", "run_id"), ("job_id",)} <= original

    for revision in ("0023", "0022", "0023"):
        (command.upgrade if revision == "0023" else command.downgrade)(cfg, revision)
        with closing(sqlite3.connect(settings.db_path)) as conn:
            assert conn.execute("SELECT id,account_id,day,run_id FROM social_daily_entries").fetchall() == [saved]
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
            assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            assert _unique_pairs(conn) == original
            ddl = conn.execute("SELECT sql FROM sqlite_master WHERE name='social_daily_entries'").fetchone()[0]
            names = Counter(re.findall(r"CONSTRAINT (\w+) UNIQUE", ddl))
            if revision == "0023":
                assert all(count == 1 for count in names.values())
                assert {"uq_social_daily_entries_account_day", "uq_social_daily_entries_account_run"} <= names.keys()
            else:
                assert names["uq_social_daily_entries_account_id"] == 2
            for day, bound in ((saved[2], None), ("2026-12-03", run)):
                with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
                    conn.execute(insert, ("conflict", account, day, bound))


def test_0022_check_names_survive_round_trip(settings):
    settings.ensure_dirs()
    cfg = alembic_config(settings.db_url)
    command.upgrade(cfg, "0021")
    snapshots = {}
    for revision in ("0021", "0022", "0021", "0022"):
        (command.downgrade if revision == "0021" and snapshots else command.upgrade)(cfg, revision)
        with closing(sqlite3.connect(settings.db_path)) as conn:
            names = []
            for table in ("content_items", "edit_document_versions"):
                ddl = conn.execute("SELECT sql FROM sqlite_master WHERE name=?", (table,)).fetchone()[0]
                names.extend(re.findall(r"CONSTRAINT (\w+) CHECK", ddl))
            assert len(names) == len(set(names))
            assert {"ck_content_items_selection_source_known", "ck_edit_document_versions_kind_known"} <= set(names)
            assert ("ck_content_items_producer_inputs" in names) == (revision == "0022")
            assert ("ck_edit_document_versions_whole_has_no_transcript" in names) == (revision == "0022")
            assert snapshots.setdefault(revision, set(names)) == set(names)
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
