"""Durable system switches stored in the database (spec §148).

The kill switch lives in the DB, not in memory, so it still works when the UI
hangs and it is checked inside every lease transaction.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, Engine, insert, select, update

from factory.backend.core.ids import utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import SystemState

KILL_SWITCH = "kill_switch"

_table = SystemState.__table__


def read_state(conn: Connection, key: str) -> dict[str, Any] | None:
    return conn.execute(select(_table.c.value).where(_table.c.key == key)).scalar_one_or_none()


def write_state(conn: Connection, key: str, value: dict[str, Any], *, actor: str) -> None:
    now = utcnow()
    changed = conn.execute(
        update(_table).where(_table.c.key == key).values(value=value, updated_by=actor, updated_at=now)
    ).rowcount
    if not changed:
        conn.execute(insert(_table).values(key=key, value=value, updated_by=actor, updated_at=now))


def kill_switch_engaged(conn: Connection) -> bool:
    state = read_state(conn, KILL_SWITCH)
    return bool(state and state.get("engaged"))


def set_kill_switch(
    engine: Engine, engaged: bool, *, actor: str, reason: str | None = None, cancel_active: bool = False
) -> None:
    """Engage / release STOP ALL. ``cancel_active`` also terminates running workers;
    their jobs return to the queue with their state preserved."""
    value = {"engaged": engaged, "reason": reason, "cancel_active": engaged and cancel_active}
    with write_transaction(engine) as conn:
        write_state(conn, KILL_SWITCH, value, actor=actor)


def get_kill_switch(engine: Engine) -> dict[str, Any]:
    with engine.connect() as conn:
        return read_state(conn, KILL_SWITCH) or {"engaged": False, "reason": None, "cancel_active": False}
