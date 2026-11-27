"""Alembic environment. The URL is passed in by factory.backend.database.migrate.

SQLite foreign keys during migrations (S1 plan G6)
---------------------------------------------------
A batch "move and copy" rebuild drops the old table. With ``PRAGMA foreign_keys=ON`` that DROP runs the
ON DELETE actions of every table that references it (e.g. ``source_scores.ai_call_id`` would become
NULL when ``ai_calls`` is rebuilt). The pragma is a no-op inside a transaction, so it is switched off
on the raw DBAPI connection before anything begins one, and switched back on before the connection
is released. Alembic runs each revision in its own transaction on SQLite (``transactional_ddl`` is
False there), so after every revision ``PRAGMA foreign_key_check`` runs inside that revision's
transaction: a violation raises and rolls that revision back. Only migration connections are
affected; every runtime connection still gets ``foreign_keys=ON`` from ``make_engine``.
"""

from __future__ import annotations

from typing import Any

from alembic import context
from sqlalchemy import Connection

from factory.backend.creative import models as creative_models  # noqa: F401 (registers creative tables)
from factory.backend.database import models  # noqa: F401  (registers tables)
from factory.backend.services import social_tables  # noqa: F401 (registers Social Hub tables)
from factory.backend.services import social_daily_tables  # noqa: F401 (registers daily creative profiles and briefs)
from factory.backend.database.base import Base, make_engine

config = context.config
target_metadata = Base.metadata


def _set_sqlite_foreign_keys(connection: Connection, enabled: bool) -> None:
    """Set the pragma on the DBAPI connection (autocommit, outside any transaction) and verify it."""
    raw = connection.connection.driver_connection
    raw.execute(f"PRAGMA foreign_keys={'ON' if enabled else 'OFF'}")
    actual = raw.execute("PRAGMA foreign_keys").fetchone()[0]
    if actual != int(enabled):
        raise RuntimeError(f"could not set SQLite foreign_keys={enabled}: a transaction is already open")


def _foreign_key_check(*, ctx: Any, step: Any, heads: Any, run_args: Any) -> None:  # noqa: ARG001
    """Runs inside the revision's transaction, after its DDL: a violation rolls the revision back."""
    violations = ctx.connection.exec_driver_sql("PRAGMA foreign_key_check").all()
    if violations:
        sample = ", ".join(f"{r[0]} row {r[1]} -> {r[2]}" for r in violations[:5])
        raise RuntimeError(f"migration {step.up_revision_id or step.down_revision_ids}: "
                           f"{len(violations)} foreign key violation(s): {sample}")


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = make_engine(config.get_main_option("sqlalchemy.url"))
    with engine.connect() as connection:
        sqlite = connection.dialect.name == "sqlite"
        if sqlite:
            _set_sqlite_foreign_keys(connection, False)     # before the first BEGIN (G6)
        try:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                render_as_batch=True,  # SQLite cannot ALTER most things in place
                compare_type=True,
                on_version_apply=[_foreign_key_check] if sqlite else [],
            )
            with context.begin_transaction():
                context.run_migrations()
        finally:
            if sqlite:
                if connection.in_transaction():
                    connection.rollback()                   # every revision has committed or rolled back
                _set_sqlite_foreign_keys(connection, True)
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
