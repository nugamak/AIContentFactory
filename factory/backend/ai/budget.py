"""Paid-AI switch, caps and atomic budget reservation (spec §126, §127, DECISIONS FA-BUDGET).

Committed default: paid AI DISABLED, daily cap 0, monthly cap 0 (USD).
Only a person changes this, through ``set_paid_ai`` (an audited command);
nothing in code, Learning or AI raises a cap. The suggested local beta caps
when the owner switches paid ranking on are USD 2 / day and USD 20 / month.

A reservation is the ``ai_calls`` row itself: it is inserted with the
estimated (maximum) cost in the same BEGIN IMMEDIATE transaction that sums
what today's and this month's calls already hold, so two workers can never
both spend the last of a cap. A call's hold on the budget is:

* its actual cost, once known;
* else its reservation while it is RESERVED / SUBMITTING / OUTCOME_UNKNOWN
  or ended with an unknown actual cost (conservative: it may have billed);
* zero after a DEFINITE_FAILURE with no actual cost (released), unless an
  answer did arrive (it failed the Factory's schema, or was not a chat
  completion): the provider may have billed it, so the reservation holds.

Different currencies are never added: a cap only counts calls in its currency.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Connection, Engine, case, func, select

from factory.backend.core.ids import utcnow
from factory.backend.core.money import INT64_MAX, MICROS_PER_UNIT, Money
from factory.backend.database.base import write_transaction
from factory.backend.database.models import AICall
from factory.backend.jobs.control import read_state, write_state
from factory.backend.services import audit

STATE_KEY = "ai.paid"
BUDGET_CURRENCY = "USD"
BETA_DAILY = Money(2 * MICROS_PER_UNIT, BUDGET_CURRENCY)      # FA-BUDGET suggestion, applied only on request
BETA_MONTHLY = Money(20 * MICROS_PER_UNIT, BUDGET_CURRENCY)

HOLDING_STATES = ("RESERVED", "SUBMITTING", "OUTCOME_UNKNOWN", "SUCCESS")
ANSWERED_FAILURES = ("INVALID_OUTPUT", "BAD_RESPONSE")     # an answer arrived: it may have been billed


class BudgetError(Exception):
    """A paid call may not start. ``code`` is stable for the UI; the message is safe to show."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class PaidAIPolicy:
    enabled: bool
    daily_cap: Money
    monthly_cap: Money
    time_zone: str

    def public(self) -> dict[str, Any]:
        return {"enabled": self.enabled, "daily_cap": self.daily_cap.public(), "monthly_cap": self.monthly_cap.public(),
                "time_zone": self.time_zone}


def get_policy(conn: Connection, time_zone: str) -> PaidAIPolicy:
    raw = read_state(conn, STATE_KEY) or {}
    return PaidAIPolicy(
        enabled=bool(raw.get("enabled", False)),
        daily_cap=Money(int(raw.get("daily_cap_micros", 0)), BUDGET_CURRENCY),
        monthly_cap=Money(int(raw.get("monthly_cap_micros", 0)), BUDGET_CURRENCY),
        time_zone=time_zone,
    )


def read_policy(engine: Engine, time_zone: str) -> PaidAIPolicy:
    with engine.connect() as conn:
        return get_policy(conn, time_zone)


def set_paid_ai(engine: Engine, *, enabled: bool, daily_cap_micros: int, monthly_cap_micros: int, actor: str,
                time_zone: str) -> PaidAIPolicy:
    """Audited command (§123A): switch paid AI and set its caps, in one transaction with the audit row.

    Only a person (UI, CLI, user:<id>) may run it: no scheduler, worker, policy, Learning, Copilot or MCP
    client ever switches paid AI on or raises a cap (FA-BUDGET, spec §127).
    """
    audit.check_person(actor)
    for name, value in (("daily cap", daily_cap_micros), ("monthly cap", monthly_cap_micros)):
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= INT64_MAX:
            raise ValueError(f"{name} must be a whole number of micros >= 0")
    if daily_cap_micros > monthly_cap_micros:
        raise ValueError("the daily cap cannot be larger than the monthly cap")
    new = {"enabled": enabled, "daily_cap_micros": daily_cap_micros, "monthly_cap_micros": monthly_cap_micros,
           "currency": BUDGET_CURRENCY}
    with write_transaction(engine) as conn:
        before = get_policy(conn, time_zone)
        old = {"enabled": before.enabled, "daily_cap_micros": before.daily_cap.amount_micros,
               "monthly_cap_micros": before.monthly_cap.amount_micros, "currency": BUDGET_CURRENCY}
        if old != new:
            write_state(conn, STATE_KEY, new, actor=actor)
            audit.record(conn, actor=actor, action="ai.paid.set", entity_type="AI_BUDGET", entity_id="factory",
                         detail={"from": old, "to": new})
        return get_policy(conn, time_zone)


def window_starts(time_zone: str, now: datetime) -> tuple[datetime, datetime]:
    """UTC start of today and of this month in the factory time zone."""
    tz = ZoneInfo(time_zone)
    local = now.astimezone(tz)
    day = datetime.combine(local.date(), time.min, tzinfo=tz)
    month = datetime.combine(local.date().replace(day=1), time.min, tzinfo=tz)
    return day.astimezone(ZoneInfo("UTC")), month.astimezone(ZoneInfo("UTC"))


def _held_since(conn: Connection, since: datetime, currency: str) -> int:
    t = AICall.__table__
    actual_known = t.c.actual_cost_micros.isnot(None) & (t.c.actual_cost_currency == currency)
    holding = t.c.state.in_(HOLDING_STATES) | t.c.error_class.in_(ANSWERED_FAILURES)
    reserved = holding & t.c.actual_cost_micros.is_(None) & (t.c.estimated_cost_currency == currency)
    held = case((actual_known, t.c.actual_cost_micros), (reserved, t.c.estimated_cost_micros), else_=0)
    return int(conn.execute(select(func.coalesce(func.sum(held), 0)).where(t.c.created_at >= since)).scalar_one())


def usage(conn: Connection, policy: PaidAIPolicy, now: datetime | None = None) -> dict[str, Any]:
    day, month = window_starts(policy.time_zone, now or utcnow())
    return {
        "today": Money(_held_since(conn, day, BUDGET_CURRENCY), BUDGET_CURRENCY).public(),
        "this_month": Money(_held_since(conn, month, BUDGET_CURRENCY), BUDGET_CURRENCY).public(),
    }


def cap_used_up(conn: Connection, policy: PaidAIPolicy, now: datetime | None = None) -> str | None:
    """DAILY_CAP or MONTHLY_CAP when what is held already reaches that cap, so no paid call can fit; else None."""
    day, month = window_starts(policy.time_zone, now or utcnow())
    if _held_since(conn, day, BUDGET_CURRENCY) >= policy.daily_cap.amount_micros:
        return "DAILY_CAP"
    if _held_since(conn, month, BUDGET_CURRENCY) >= policy.monthly_cap.amount_micros:
        return "MONTHLY_CAP"
    return None


def check_reservation(conn: Connection, policy: PaidAIPolicy, estimate: Money, now: datetime) -> None:
    """Raise BudgetError unless ``estimate`` fits every cap. Call inside the reserving write transaction."""
    if not policy.enabled:
        raise BudgetError("PAID_AI_DISABLED", "Paid AI is switched off (the committed default).")
    if estimate.currency != BUDGET_CURRENCY:
        raise BudgetError("CURRENCY_MISMATCH",
                          f"This model is priced in {estimate.currency}; the caps are in {BUDGET_CURRENCY}.")
    day, month = window_starts(policy.time_zone, now)
    if _held_since(conn, day, BUDGET_CURRENCY) + estimate.amount_micros > policy.daily_cap.amount_micros:
        raise BudgetError("DAILY_CAP", "Today's paid-AI cap would be exceeded.")
    if _held_since(conn, month, BUDGET_CURRENCY) + estimate.amount_micros > policy.monthly_cap.amount_micros:
        raise BudgetError("MONTHLY_CAP", "This month's paid-AI cap would be exceeded.")
