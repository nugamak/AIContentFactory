"""Migrations and database backups (spec §120, §122, §146).

Alembic is configured in code, so there is no alembic.ini to keep in sync.
Before any upgrade of an existing database, a consistent online backup is
written to data/backups/.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass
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
    # ConfigParser consumes percent signs even when the path was supplied in code.
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR).replace("%", "%%"))
    cfg.set_main_option("sqlalchemy.url", db_url.replace("%", "%%"))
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


@dataclass(frozen=True)
class StartupSchema:
    current: str
    head: str | None
    action: str | None


def startup_schema(db_path: Path, db_url: str) -> StartupSchema:
    """Read the operator's SQLite file without creating a DB or running a migration."""
    scripts = ScriptDirectory.from_config(alembic_config(db_url))
    head = scripts.get_current_head()
    empty = StartupSchema("empty", head, "Run `factory init` to initialize this data directory.")
    incompatible = StartupSchema("unrecognized", head,
                                 "Check FACTORY_DATA_DIR and open the Factory version that owns this database.")
    try:
        if not db_path.exists():
            return empty
        with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as conn:
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not tables:
                return empty
            if "alembic_version" not in tables:
                return incompatible
            revisions = conn.execute("SELECT version_num FROM alembic_version LIMIT 2").fetchall()
    except (OSError, sqlite3.Error):
        return StartupSchema("unreadable", head, "Check FACTORY_DATA_DIR, file access and SQLite database health.")
    if revisions == [(head,)]:
        return StartupSchema(head, head, None)
    if len(revisions) == 1 and any(node.revision == revisions[0][0] for node in scripts.walk_revisions()):
        return StartupSchema(revisions[0][0], head, "Run `factory db upgrade` to back up and upgrade this database.")
    return incompatible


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
