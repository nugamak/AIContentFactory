"""YouTube quota ledger and allowance checks (spec §29A, DECISIONS FA-YOUTUBE).

Quota is its own resource, counted in the provider's units, never in Money.

Every request is booked BEFORE it is sent, inside a short BEGIN IMMEDIATE
transaction that also checks:

* the Factory's configured daily allowance for the bucket (configs/youtube.toml);
* for search calls, the profile's own daily allocation (per-profile split);
* whether the provider already answered "quota exceeded" today.

So two runs can never both spend the last call, and a caller that no longer owns
the run books nothing more: the run must still be RUNNING and its job held with
the caller's lease token (the run fence, P5-FENCE), checked in the same
transaction, so a cancelled run and a worker whose lease was reclaimed both stop.
The ledger is the Factory's record; Google's counter stays the authority, which is why a provider's own
"quota exceeded" answer stops further requests for that quota day. A request
that is booked counts even if it fails afterwards (Google charges failed
requests too); only one that provably never left the machine is NOT_SENT.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Connection, Engine, func, insert, select, update

from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.database.base import SQLITE_BEGIN_OPTION, write_transaction
from factory.backend.database.models import QuotaLedgerEntry
from factory.backend.discovery.config import YouTubeConfig
from factory.backend.jobs import fence

PROVIDER = "YOUTUBE"
SEARCH_BUCKET = "SEARCH"
_ledger = QuotaLedgerEntry.__table__


class QuotaRefused(Exception):
    """The request was not sent: an allowance is used up. ``code`` is stable for the UI."""

    def __init__(self, code: str, bucket: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.bucket = bucket


class RunStopped(Exception):
    """The request was not sent: the caller no longer owns the run (cancelled, closed or its lease was reclaimed)."""


def quota_day(cfg: YouTubeConfig, now: datetime) -> str:
    return now.astimezone(ZoneInfo(cfg.api.quota_time_zone)).date().isoformat()


def used(conn: Connection, bucket: str, day: str, *, profile_id: str | None = None) -> int:
    query = select(func.coalesce(func.sum(_ledger.c.units), 0)).where(
        _ledger.c.provider == PROVIDER, _ledger.c.bucket == bucket, _ledger.c.quota_day == day,
        _ledger.c.outcome != "NOT_SENT")
    if profile_id is not None:
        query = query.where(_ledger.c.profile_id == profile_id)
    return int(conn.execute(query).scalar_one())


def provider_exhausted(conn: Connection, bucket: str, day: str) -> bool:
    return conn.execute(select(_ledger.c.id).where(
        _ledger.c.provider == PROVIDER, _ledger.c.bucket == bucket, _ledger.c.quota_day == day,
        _ledger.c.outcome == "QUOTA_EXCEEDED").limit(1)).first() is not None


def bucket_status(conn: Connection, cfg: YouTubeConfig, now: datetime, *, profile_id: str | None = None,
                  profile_allocation: int | None = None) -> dict[str, Any]:
    """What a person needs to see: allowance, used today, left, and whether Google said stop."""
    day = quota_day(cfg, now)
    out: dict[str, Any] = {"quota_day": day, "time_zone": cfg.api.quota_time_zone,
                           "facts_version": cfg.api.facts_version, "buckets": {}}
    for name, bucket in cfg.buckets.items():
        spent = used(conn, name, day)
        out["buckets"][name] = {
            "unit": bucket.unit, "factory_allowance": bucket.factory_allowance_per_day,
            "google_default": bucket.google_default_per_day, "used": spent,
            "left": max(0, bucket.factory_allowance_per_day - spent),
            "provider_exhausted": provider_exhausted(conn, name, day),
        }
    if profile_id is not None and profile_allocation is not None:
        spent = used(conn, SEARCH_BUCKET, day, profile_id=profile_id)
        out["profile"] = {"allocation": profile_allocation, "used": spent, "left": max(0, profile_allocation - spent)}
    return out


def search_calls_left(conn: Connection, cfg: YouTubeConfig, now: datetime, profile_id: str,
                      profile_allocation: int) -> tuple[int, str | None]:
    """How many search calls this profile may still make today, and why not, if none.

    A run also needs metadata reads. An upload-only limit is independent of Discovery.
    """
    day = quota_day(cfg, now)
    methods = ("search.list", "videos.list", "channels.list", "playlistItems.list")
    for name in dict.fromkeys(cfg.operations[method].bucket for method in methods):
        bucket = cfg.buckets[name]
        if provider_exhausted(conn, name, day):
            return 0, "PROVIDER_QUOTA_EXHAUSTED"
        if name != SEARCH_BUCKET and used(conn, name, day) >= bucket.factory_allowance_per_day:
            return 0, "FACTORY_ALLOWANCE_EXHAUSTED"
    factory_left = cfg.buckets[SEARCH_BUCKET].factory_allowance_per_day - used(conn, SEARCH_BUCKET, day)
    profile_left = profile_allocation - used(conn, SEARCH_BUCKET, day, profile_id=profile_id)
    if factory_left <= 0:
        return 0, "FACTORY_ALLOWANCE_EXHAUSTED"
    if profile_left <= 0:
        return 0, "PROFILE_ALLOCATION_EXHAUSTED"
    return min(factory_left, profile_left), None


@dataclass
class Ticket:
    """One booked request. The provider sets the outcome after the request."""

    id: str
    operation: str
    outcome: str = "ERROR"               # what an unexpected exit leaves: the request may have gone out
    http_status: int | None = None
    reason: str | None = None

    def settle(self, outcome: str, *, http_status: int | None = None, reason: str | None = None) -> None:
        self.outcome, self.http_status, self.reason = outcome, http_status, (reason or None) and reason[:40]


@dataclass
class QuotaGuard:
    engine: Engine
    cfg: YouTubeConfig
    credential: str                      # KEYRING | ENVIRONMENT | FIXTURE
    run_id: str | None = None
    profile_id: str | None = None
    account_id: str | None = None
    search_allocation: int | None = None   # the profile's daily search calls
    clock: Callable[[], datetime] = utcnow
    lease_token: str | None = None       # the worker's job lease: required with ``run_id`` (the run fence)

    def __post_init__(self) -> None:
        if self.run_id is not None and not self.lease_token:
            raise ValueError("a run-owned quota guard needs its worker's lease token")

    @contextmanager
    def request(self, operation: str) -> Iterator[Ticket]:
        with write_transaction(self.engine) as conn:
            ticket = self.reserve_in(conn, operation)
        try:
            yield ticket
        finally:
            with write_transaction(self.engine) as conn:
                self.settle_in(conn, ticket)

    def _require_writer(self, conn: Connection) -> None:
        if conn.engine is not self.engine or not conn.in_transaction():
            raise ValueError("Quota must use a write transaction from this guard's engine")
        if conn.dialect.name == "sqlite" and conn.get_execution_options().get(SQLITE_BEGIN_OPTION) not in ("IMMEDIATE", "EXCLUSIVE"):
            raise ValueError("Quota requires a SQLite writer transaction")

    def reserve_in(self, conn: Connection, operation: str) -> Ticket:
        """Reserve before dispatch, in the same writer transaction as the caller's durable intent."""
        self._require_writer(conn)
        op = self.cfg.operations.get(operation)
        if op is None:
            raise ValueError(f"no quota cost configured for {operation!r}")
        ticket = Ticket(new_ulid(), operation)
        bucket, units = op.bucket, op.units
        now = self.clock()
        day = quota_day(self.cfg, now)
        allowance = self.cfg.buckets[bucket].factory_allowance_per_day
        if self.run_id is not None and not fence.is_owner(conn, self.run_id, self.lease_token or ""):
            raise RunStopped(self.run_id)
        if provider_exhausted(conn, bucket, day):
            raise QuotaRefused("PROVIDER_QUOTA_EXHAUSTED", bucket,
                               "YouTube reported the daily quota as used up; requests wait for the next quota day.")
        if used(conn, bucket, day) + units > allowance:
            raise QuotaRefused("FACTORY_ALLOWANCE_EXHAUSTED", bucket,
                               f"The Factory's daily {bucket.lower()} allowance is used up.")
        if bucket == SEARCH_BUCKET and self.profile_id is not None and self.search_allocation is not None:
            if used(conn, bucket, day, profile_id=self.profile_id) + units > self.search_allocation:
                raise QuotaRefused("PROFILE_ALLOCATION_EXHAUSTED", bucket,
                                   "This profile's daily search allocation is used up.")
        conn.execute(insert(_ledger).values(
            id=ticket.id, provider=PROVIDER, bucket=bucket, operation=ticket.operation, units=units,
            quota_day=day, run_id=self.run_id, profile_id=self.profile_id, account_id=self.account_id,
            credential=self.credential, cost_source=self.cfg.api.facts_version, outcome="RESERVED",
            created_at=now))
        return ticket

    def settle_in(self, conn: Connection, ticket: Ticket) -> None:
        """Record the original booked cost with the caller's outcome. Identical replay preserves its timestamp."""
        self._require_writer(conn)
        if ticket.outcome not in ("OK", "ERROR", "QUOTA_EXCEEDED", "NOT_SENT"):
            raise ValueError("Invalid final quota outcome")
        scope = (_ledger.c.id == ticket.id, _ledger.c.provider == PROVIDER, _ledger.c.operation == ticket.operation,
                 _ledger.c.account_id == self.account_id, _ledger.c.credential == self.credential,
                 _ledger.c.profile_id == self.profile_id, _ledger.c.run_id == self.run_id)
        # Recording a request already sent must remain possible after its initiating lease was lost.
        result = conn.execute(update(_ledger).where(*scope, _ledger.c.outcome == "RESERVED").values(
            outcome=ticket.outcome, http_status=ticket.http_status, reason=ticket.reason,
            units=0 if ticket.outcome == "NOT_SENT" else _ledger.c.units, settled_at=self.clock()))
        if result.rowcount == 1:
            return
        prior = conn.execute(select(_ledger.c.outcome, _ledger.c.http_status, _ledger.c.reason).where(*scope)).one_or_none()
        if prior != (ticket.outcome, ticket.http_status, ticket.reason):
            raise ValueError("Quota reservation does not match this settlement")
