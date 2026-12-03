"""Upgrade a populated 0009 database in place; verify the automatic backup and safe downgrade."""
import sqlite3
from contextlib import closing

from alembic import command

from factory.backend.database.base import make_engine, make_session_factory
from factory.backend.database.migrate import alembic_config, current_revision, upgrade
from factory.backend.services.config_service import seed_from_files
from factory.backend.services.youtube_channels import save_channel


def existing_rows(path):
    with closing(sqlite3.connect(path)) as db:
        tables = [name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
                  if name not in {"alembic_version", "publications", "source_rights_history", "publication_attempts",
                                  "youtube_package_markers", "youtube_upload_observations", "youtube_transfers",
                                  "creative_versions", "creative_references"}]
        return {table: db.execute(f'SELECT * FROM "{table}" ORDER BY rowid').fetchall() for table in tables}


def test_populated_upgrade_backup_and_empty_downgrade(settings):
    settings.ensure_dirs()
    config = alembic_config(settings.db_url)
    command.upgrade(config, "0009")
    engine = make_engine(settings.db_url)
    try:
        with make_session_factory(engine).begin() as session:
            seed_from_files(session, settings.configs_dir)
        save_channel(engine, "gaming", "UC" + "a" * 22)
        save_channel(engine, "food", "UC" + "a" * 22)
    finally:
        engine.dispose()
    before = existing_rows(settings.db_path)
    assert len(before["platform_connections"]) == 2
    backup = upgrade(settings.db_url, settings.db_path, settings.backups_dir)
    assert current_revision(settings.db_url) == "0021"
    assert backup and existing_rows(backup) == before
    # Upgrading declared YouTube destinations never seeds mock social grants or publication history.
    empty_hub = {name: [] for name in ("social_links", "social_requests", "social_reservations", "social_events",
                                       "social_templates", "social_daily_profiles", "social_daily_entries", "social_batch_previews")}
    assert existing_rows(settings.db_path) == {**before, **empty_hub}
    with closing(sqlite3.connect(backup)) as db:
        assert db.execute("SELECT version_num FROM alembic_version").fetchone() == ("0009",)
        assert db.execute("SELECT name FROM sqlite_master WHERE name='youtube_package_markers'").fetchall() == []
    with closing(sqlite3.connect(settings.db_path)) as db:
        assert db.execute("SELECT * FROM publications").fetchall() == []
        assert db.execute("SELECT * FROM source_rights_history").fetchall() == []
        assert db.execute("SELECT * FROM publication_attempts").fetchall() == []
        assert db.execute("SELECT * FROM youtube_package_markers").fetchall() == []
        assert db.execute("SELECT * FROM youtube_transfers").fetchall() == []
        assert db.execute("SELECT * FROM youtube_upload_observations").fetchall() == []
        assert db.execute("SELECT * FROM creative_versions").fetchall() == []
        assert db.execute("SELECT * FROM creative_references").fetchall() == []
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    command.downgrade(config, "0009")
    assert current_revision(settings.db_url) == "0009" and existing_rows(settings.db_path) == before
    with closing(sqlite3.connect(settings.db_path)) as db:
        assert db.execute("SELECT name FROM sqlite_master WHERE name IN "
                          "('publications','youtube_package_markers','youtube_upload_observations','youtube_transfers','uq_platform_connections_id_account',"
                          "'uq_review_decisions_id_item_edit')"
                          ).fetchall() == []
