"""Audit rows for changes caused by a person, Copilot, an MCP client or a policy (spec §123A).

A command writes its audit row with ``record`` on the same connection, inside
the same transaction as the change, so there is never a change without its
row or a row without its change. Mechanical worker transitions are not
audited here; the queue records them with the job.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import Connection, insert

from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.database.models import AuditLog

# Typed actor strings (spec §123A). They must fit audit_log.actor (40 characters).
ACTOR_RE = re.compile(
    r"^(ui|cli|scheduler|learning|seed"
    r"|(user|worker|policy|copilot|mcp-client):[A-Za-z0-9][A-Za-z0-9._-]*)$"
)
MAX_ACTOR_LENGTH = 40


def check_actor(actor: str) -> str:
    if len(actor) > MAX_ACTOR_LENGTH or not ACTOR_RE.fullmatch(actor):
        raise ValueError(f"not a typed actor: {actor!r}")
    return actor


def record(conn: Connection, *, actor: str, action: str, entity_type: str, entity_id: str,
           detail: dict[str, Any] | None = None) -> None:
    conn.execute(insert(AuditLog.__table__).values(
        id=new_ulid(), at=utcnow(), actor=check_actor(actor), action=action, entity_type=entity_type,
        entity_id=entity_id, detail=detail,
    ))
