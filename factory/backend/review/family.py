"""The job family of one approval-master producer identity (DECISIONS S2.2-FAMILY, S2.2-STATES, S2.2-QUEUE).

A producer identity owns the globally unique job keys ``k(n) = "s2ar:" + producer_key[:52] + ":g" + n``. Discovery
probes k(0), k(1), ... by the unique ``jobs.idempotency_key`` index and stops at the first missing key, so the
generations are CONTIGUOUS and a new generation is always that first missing index (the last existing one + 1). Only
the last generation can still move: a generation is added only above a CANCELLED or COMPLETED one, and those states
have no transitions. For the last generation:

* none -> create k(0);
* QUEUED / LEASED / RUNNING / RETRY_SCHEDULED / WAITING_RESOURCE -> that job (deduplicated);
* FAILED / DEAD_LETTER -> ``requeue_in`` the SAME row (attempts reset);
* CANCELLED / COMPLETED -> create the next generation. The caller has already answered READY when a valid COMPLETE
  master exists, so a COMPLETED job reaching this point left no valid master.

Any other state (WAITING_APPROVAL, WAITING_QUOTA, PUBLISH_STATUS_UNKNOWN: the render never uses them), an earlier
generation that can still move, a row of another stage or identity, or an ``enqueue_in`` that does not create the new
generation is an invariant failure, never a silently adopted row. Everything runs on the caller's BEGIN IMMEDIATE
transaction; the global UNIQUE key stays the structural guard.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Connection, select

from factory.backend.database.models import Job
from factory.backend.jobs.queue import JobSpec, enqueue_in, requeue_in
from factory.backend.jobs.states import JobState

_jobs = Job.__table__
S = JobState

PREFIX = "s2ar:"
KEY_CHARS = 52
LIVE = frozenset({S.QUEUED, S.LEASED, S.RUNNING, S.RETRY_SCHEDULED, S.WAITING_RESOURCE})
RETRYABLE = frozenset({S.FAILED, S.DEAD_LETTER})
CLOSED = frozenset({S.CANCELLED, S.COMPLETED})
SUPPORTED = LIVE | RETRYABLE | CLOSED
_PRODUCER_KEY = re.compile(r"^[0-9a-f]{64}$")


class FamilyInvariant(RuntimeError):
    """The family is not in a state this design can produce (a bug or a hand-edited database): stop, adopt nothing."""


def key(producer_key: str, generation: int) -> str:
    if not _PRODUCER_KEY.fullmatch(producer_key):
        raise ValueError("a producer key is 64 lowercase hex characters")
    if type(generation) is not int or generation < 0:
        raise ValueError("a generation is a non-negative integer")
    value = f"{PREFIX}{producer_key[:KEY_CHARS]}:g{generation}"
    if len(value) > 64:
        raise ValueError(f"job key too long: {value!r}")
    return value


def generations(conn: Connection, *, stage: str, producer_key: str) -> list[dict[str, Any]]:
    """The family's job rows in generation order, up to the first missing key. Every row must be this stage's job for
    exactly this producer key, and every generation before the last one must be CANCELLED or COMPLETED."""
    rows: list[dict[str, Any]] = []
    while True:
        row = conn.execute(select(_jobs).where(_jobs.c.idempotency_key == key(producer_key, len(rows)))
                           ).mappings().first()
        if row is None:
            break
        if row["stage"] != stage or (row["payload"] or {}).get("producer_key") != producer_key:
            raise FamilyInvariant(f"job {row['id']} under {row['idempotency_key']} is not this family's job")
        rows.append(dict(row))
    for row in rows[:-1]:
        if JobState(row["state"]) not in CLOSED:
            raise FamilyInvariant(f"job {row['id']} of an earlier generation is {row['state']}")
    if rows and JobState(rows[-1]["state"]) not in SUPPORTED:
        raise FamilyInvariant(f"job {rows[-1]['id']} is {rows[-1]['state']}, a state the render never uses")
    return rows


@dataclass(frozen=True)
class Ensured:
    job_id: str
    generation: int
    action: str              # CREATED, EXISTING or REQUEUED


def ensure(conn: Connection, *, stage: str, producer_key: str, spec_for: Callable[[str], JobSpec]) -> Ensured:
    """The one job that works for this identity, per the table above. ``spec_for(idempotency_key)`` builds a new
    generation's job."""
    rows = generations(conn, stage=stage, producer_key=producer_key)
    if not rows:
        return _create(conn, producer_key, 0, spec_for)
    last, generation = rows[-1], len(rows) - 1
    state = JobState(last["state"])
    if state in LIVE:
        return Ensured(last["id"], generation, "EXISTING")
    if state in RETRYABLE:
        requeue_in(conn, last["id"])
        return Ensured(last["id"], generation, "REQUEUED")
    return _create(conn, producer_key, generation + 1, spec_for)


def _create(conn: Connection, producer_key: str, generation: int,
            spec_for: Callable[[str], JobSpec]) -> Ensured:
    idempotency_key = key(producer_key, generation)
    spec = spec_for(idempotency_key)
    if spec.idempotency_key != idempotency_key:
        raise ValueError("the job spec must carry the family key it was built for")
    result = enqueue_in(conn, spec)
    if not result.created:
        raise FamilyInvariant(f"{idempotency_key} already exists although discovery stopped there")
    return Ensured(result.job_id, generation, "CREATED")
