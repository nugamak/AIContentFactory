"""SQLAlchemy base, portable column types and the engine with SQLite pragmas."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, DateTime, Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.types import TypeDecorator

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    pass


Base.metadata.naming_convention = NAMING_CONVENTION


class UTCDateTime(TypeDecorator[datetime]):
    """Stores UTC; accepts only timezone-aware datetimes; returns aware UTC.

    SQLite has no time zone support, so values are stored as naive UTC. The
    same column maps to TIMESTAMP on PostgreSQL later without code changes.
    """

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime rejected: store timezone-aware UTC values only")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC)


SQLITE_PRAGMAS = (
    "PRAGMA journal_mode=WAL",      # spec §120
    "PRAGMA busy_timeout=5000",
    "PRAGMA synchronous=NORMAL",
    "PRAGMA foreign_keys=ON",
)


def make_engine(url: str, *, echo: bool = False) -> Engine:
    if url.startswith("sqlite:///"):
        db_file = Path(url.removeprefix("sqlite:///"))
        if str(db_file) not in ("", ":memory:"):
            db_file.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, echo=echo, future=True)

    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def _set_pragmas(dbapi_connection: Any, _record: Any) -> None:
            # Let SQLAlchemy emit BEGIN itself (see _begin) instead of the
            # sqlite3 module's implicit, deferred transactions.
            dbapi_connection.isolation_level = None
            cursor = dbapi_connection.cursor()
            for pragma in SQLITE_PRAGMAS:
                cursor.execute(pragma)
            cursor.close()

        @event.listens_for(engine, "begin")
        def _begin(connection: Any) -> None:
            mode = connection.get_execution_options().get(SQLITE_BEGIN_OPTION, "DEFERRED")
            if mode not in _BEGIN_MODES:
                raise ValueError(f"unknown SQLite BEGIN mode {mode!r}")
            connection.exec_driver_sql(f"BEGIN {mode}")

    return engine


# Execution option for write transactions that must not be upgraded from a
# read lock later: `engine.connect().execution_options(sqlite_begin="IMMEDIATE")`.
# BEGIN IMMEDIATE takes the write lock up front, so two workers leasing at the
# same moment wait on busy_timeout instead of failing with "database is locked".
SQLITE_BEGIN_OPTION = "sqlite_begin"
_BEGIN_MODES = frozenset({"DEFERRED", "IMMEDIATE", "EXCLUSIVE"})


@contextmanager
def write_transaction(engine: Engine) -> Iterator[Connection]:
    """A short BEGIN IMMEDIATE transaction on SQLite (a plain one elsewhere).

    Never hold it around FFmpeg, AI, network or GPU work (spec §121).
    """
    options = {SQLITE_BEGIN_OPTION: "IMMEDIATE"} if engine.dialect.name == "sqlite" else {}
    with engine.connect().execution_options(**options) as connection, connection.begin():
        yield connection


def make_session_factory(engine: Engine) -> sessionmaker:
    # expire_on_commit=False: objects stay readable after a short transaction ends,
    # which keeps transactions short around slow work (spec §121).
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)
