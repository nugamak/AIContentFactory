"""The run fence: who may still write for a discovery run (DECISIONS P5-FENCE).

A run is owned by the worker that holds its job's lease. ``lease()`` writes a
fresh ULID token; reclaim, cancel, fail and defer clear it in the same
transaction. So a worker whose lease was taken back (and perhaps given to a
newer attempt) no longer matches ``jobs.lease_token``, whatever its attempt
number is (``jobs.attempts`` can be decremented or reset, so it cannot fence).

The expiry time is deliberately not compared: a slow worker is fenced the
moment its lease is reclaimed, not by the clock.

Every statement that starts or records something new for a run uses this one
predicate, inside the transaction that writes it.
"""

from __future__ import annotations

from sqlalchemy import Connection, exists, select
from sqlalchemy.sql.elements import ColumnElement

from factory.backend.database.models import DiscoveryRun, Job

_runs = DiscoveryRun.__table__
_jobs = Job.__table__

# States of a job a worker holds: LEASED (taken) and RUNNING (started).
HELD_STATES = ("LEASED", "RUNNING")


def run_owned(run_id: object, lease_token: str, *, running: bool = True) -> ColumnElement[bool]:
    """EXISTS: the run (``run_id``: a value or an outer column) is RUNNING and its job is held with ``lease_token``.

    ``running=False`` drops the run-state test, for the one place that moves the run
    out of QUEUED (``_begin``) and for ``fail``, which closes a QUEUED or RUNNING run.
    """
    if not lease_token:
        raise ValueError("the run fence needs the lease token (there is no unfenced mode)")
    run, job = _runs.alias("fence_run"), _jobs.alias("fence_job")
    conditions = [run.c.id == run_id, job.c.id == run.c.job_id, job.c.lease_token == lease_token,
                  job.c.state.in_(HELD_STATES)]
    if running:
        conditions.append(run.c.state == "RUNNING")
    return exists().where(*conditions)


def is_owner(conn: Connection, run_id: str, lease_token: str, *, running: bool = True) -> bool:
    return bool(conn.execute(select(run_owned(run_id, lease_token, running=running))).scalar())
