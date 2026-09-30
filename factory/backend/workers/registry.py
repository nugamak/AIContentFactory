"""The ``workers`` table: who is running, since when, and whether to stop (report section U)."""

from __future__ import annotations

import socket
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import Engine, insert, select, update

from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.core.process import ProcessIdentity
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Worker

_workers = Worker.__table__


class WorkerState(StrEnum):
    IDLE = "IDLE"
    BUSY = "BUSY"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"
    DEAD = "DEAD"        # found dead by the supervisor or by crash recovery


LIVE_STATES = (WorkerState.IDLE.value, WorkerState.BUSY.value, WorkerState.STOPPING.value)


def register_worker(engine: Engine, kind: str, identity: ProcessIdentity) -> str:
    worker_uuid = new_ulid()
    now = utcnow()
    with write_transaction(engine) as conn:
        conn.execute(insert(_workers).values(
            worker_uuid=worker_uuid, kind=kind, pid=identity.pid, process_create_time=identity.create_time,
            host=socket.gethostname()[:80], state=WorkerState.IDLE.value, started_at=now, heartbeat_at=now,
        ))
    return worker_uuid


def beat(engine: Engine, worker_uuid: str) -> bool:
    """Record a heartbeat; returns True if a stop was requested."""
    now = utcnow()
    with write_transaction(engine) as conn:
        conn.execute(update(_workers).where(_workers.c.worker_uuid == worker_uuid).values(heartbeat_at=now))
        requested = conn.execute(
            select(_workers.c.stop_requested_at).where(_workers.c.worker_uuid == worker_uuid)
        ).scalar_one_or_none()
    return requested is not None


def set_state(engine: Engine, worker_uuid: str, state: WorkerState, *, job_id: str | None = None) -> None:
    with write_transaction(engine) as conn:
        conn.execute(update(_workers).where(_workers.c.worker_uuid == worker_uuid)
                     .values(state=state.value, current_job_id=job_id, heartbeat_at=utcnow()))


def mark_finished(engine: Engine, worker_uuid: str, state: WorkerState, *, exit_code: int | None = None,
                  now: datetime | None = None) -> None:
    with write_transaction(engine) as conn:
        conn.execute(update(_workers).where(_workers.c.worker_uuid == worker_uuid)
                     .values(state=state.value, current_job_id=None, stopped_at=now or utcnow(),
                             exit_code=exit_code))


def request_stop(engine: Engine, worker_uuids: list[str] | None = None) -> int:
    """Ask workers to stop after their current job (all live workers if None)."""
    now = utcnow()
    stmt = update(_workers).where(_workers.c.state.in_(LIVE_STATES), _workers.c.stop_requested_at.is_(None))
    if worker_uuids is not None:
        stmt = stmt.where(_workers.c.worker_uuid.in_(worker_uuids))
    with write_transaction(engine) as conn:
        return conn.execute(stmt.values(stop_requested_at=now)).rowcount


def live_workers(engine: Engine) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(select(_workers).where(_workers.c.state.in_(LIVE_STATES))
                            .order_by(_workers.c.started_at)).mappings().all()
    return [dict(r) for r in rows]


def find_by_pid(engine: Engine, pid: int, create_time: float) -> dict[str, Any] | None:
    with engine.connect() as conn:
        rows = conn.execute(select(_workers).where(_workers.c.pid == pid)
                            .order_by(_workers.c.started_at.desc())).mappings().all()
    for row in rows:
        if abs(row["process_create_time"] - create_time) <= 1.0:
            return dict(row)
    return None
