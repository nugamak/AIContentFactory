"""Migrations and database backups (spec §120, §122, §146).

Alembic is configured in code, so there is no alembic.ini to keep in sync.
Before any upgrade of an existing database, a consistent online backup is
written to data/backups/.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from tempfile import NamedTemporaryFile
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

from factory.backend.database.base import make_engine

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


def alembic_config(db_url: str) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def head_revision(db_url: str) -> str | None:
    return ScriptDirectory.from_config(alembic_config(db_url)).get_current_head()


def current_revision(db_url: str) -> str | None:
    engine = make_engine(db_url)
    try:
        with engine.connect() as connection:
            return MigrationContext.configure(connection).get_current_revision()
    finally:
        engine.dispose()


def backup_sqlite(db_path: Path, backups_dir: Path, label: str) -> Path | None:
    """Online backup with sqlite3's backup API: safe while other readers are open."""
    if not db_path.is_file():
        return None
    from factory.backend.core.ids import utcnow

    backups_dir.mkdir(parents=True, exist_ok=True)
    stamp = utcnow().strftime("%Y%m%dT%H%M%SZ")
    with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as source:
        # SQLite reopens a closed file on Windows. Reserve a unique pathname first,
        # even when two processes back up with the same timestamp and label.
        with NamedTemporaryFile(dir=backups_dir, prefix=f"factory-{stamp}-", suffix=f"-{label}.sqlite3",
                                delete=False) as reserved:
            target = Path(reserved.name)
        try:
            with closing(sqlite3.connect(target)) as dest:
                source.backup(dest)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
    return target


def upgrade(db_url: str, db_path: Path | None = None, backups_dir: Path | None = None) -> Path | None:
    """Upgrade to head. Returns the backup path if a backup was made."""
    backup = None
    if db_path is not None and backups_dir is not None and db_path.is_file():
        if current_revision(db_url) != head_revision(db_url):
            backup = backup_sqlite(db_path, backups_dir, "pre-upgrade")
    command.upgrade(alembic_config(db_url), "head")
    return backup
