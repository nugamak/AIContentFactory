"""Shared FastAPI dependencies: settings, engine, sessions, queue, telemetry."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from factory.backend.database.base import write_transaction
from factory.backend.jobs.queue import JobQueue
from factory.backend.services.telemetry import Telemetry
from factory.backend.settings import Settings


def settings(request: Request) -> Settings:
    return request.app.state.settings


def engine(request: Request) -> Engine:
    return request.app.state.engine


def telemetry(request: Request) -> Telemetry:
    return request.app.state.telemetry


def queue(request: Request) -> JobQueue:
    s: Settings = request.app.state.settings
    return JobQueue(request.app.state.engine, lease_ttl_s=s.lease_ttl_s, retry_base_s=s.retry_base_s,
                    retry_cap_s=s.retry_cap_s)


def read_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


def write_session(request: Request) -> Iterator[Session]:
    """One short transaction per request; committed only if the handler succeeds."""
    with request.app.state.session_factory.begin() as session:
        yield session


def short_write_session(request: Request) -> Iterator[Session]:
    """Reserve the writer before reading state for a short database mutation."""
    with write_transaction(engine(request)) as connection:
        with Session(connection) as session, session.begin():
            yield session
