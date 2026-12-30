"""Costs from recorded AI calls only (spec §125, "no truthful data -> no number").

* no call today            -> spent is None (the UI shows "—")
* calls with known cost 0  -> spent is [0 in that currency] (a real zero)
* calls with unknown cost  -> counted in unknown_cost_calls; the known part is
  shown and marked partial, never filled in with a guess
* a call still holding its reservation (reserved, submitting, outcome
  unknown) counts with its reserved maximum until its actual cost is known;
  a definite failure that never got an answer released its reservation and
  counts as released_calls, not as spending (same rule as ai/budget.py)

Amounts are Money (spec §125A): integer micros + currency, one total per
currency, never added across currencies.
"""

from __future__ import annotations

from datetime import datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from factory.backend.ai.budget import ANSWERED_FAILURES
from factory.backend.core.ids import utcnow
from factory.backend.core.money import Money, stored_money, totals_by_currency
from factory.backend.database.models import AICall


def _estimated(call: AICall) -> Money | None:
    return stored_money(call.estimated_cost_micros, call.estimated_cost_currency)


def _actual(call: AICall) -> Money | None:
    return stored_money(call.actual_cost_micros, call.actual_cost_currency)


def _call_cost(call: AICall) -> Money | None:
    actual = _actual(call)
    return actual if actual is not None else _estimated(call)


def _public(money: Money | None) -> dict[str, Any] | None:
    return None if money is None else money.public()


def day_start_utc(tz_name: str, now: datetime | None = None) -> datetime:
    now = now or utcnow()
    tz = ZoneInfo(tz_name)
    local_midnight = datetime.combine(now.astimezone(tz).date(), time.min, tzinfo=tz)
    return local_midnight.astimezone(ZoneInfo("UTC"))


def _released(call: AICall) -> bool:
    return (call.state == "DEFINITE_FAILURE" and _actual(call) is None
            and call.error_class not in ANSWERED_FAILURES)


def summarize_calls(calls: list[AICall]) -> dict[str, Any]:
    released = [c for c in calls if _released(c)]
    counted = [c for c in calls if not _released(c)]
    known = [cost for c in counted if (cost := _call_cost(c)) is not None]
    return {
        "calls": len(calls),
        # A missing success is also normal while a request or its outcome is unresolved.
        # Neither the outcome nor the reservation alone tells us what was billed.
        "failed_calls": sum(c.state == "DEFINITE_FAILURE" for c in calls),
        "pending_calls": sum(c.state in ("RESERVED", "SUBMITTING") for c in calls),
        "unknown_outcome_calls": sum(c.state == "OUTCOME_UNKNOWN" for c in calls),
        "spent": [m.public() for m in totals_by_currency(known)] if known else None,
        "unknown_cost_calls": len(counted) - len(known),
        "released_calls": len(released),
        "input_tokens": sum(c.input_tokens or 0 for c in calls) if calls else None,
        "output_tokens": sum(c.output_tokens or 0 for c in calls) if calls else None,
    }


def costs_today(session: Session, tz_name: str, *, now: datetime | None = None) -> dict[str, Any]:
    start = day_start_utc(tz_name, now)
    calls = list(session.scalars(select(AICall).where(AICall.created_at >= start).order_by(AICall.created_at.desc())))
    by_role: dict[str, list[AICall]] = {}
    for c in calls:
        by_role.setdefault(c.role, []).append(c)
    return {
        "day_start": start.isoformat(),
        "time_zone": tz_name,
        **summarize_calls(calls),
        "by_role": [{"role": role, "model": group[0].model, **summarize_calls(group)} for role, group in sorted(by_role.items())],
        "recent": [
            {
                "provider": c.provider, "model": c.model, "role": c.role, "success": c.success, "state": c.state,
                "owner": c.owner_scope, "discovery_run_id": c.discovery_run_id, "account_id": c.account_id,
                "input_tokens": c.input_tokens, "output_tokens": c.output_tokens,
                "estimated_cost": _public(_estimated(c)), "actual_cost": _public(_actual(c)),
                "latency_ms": c.latency_ms, "created_at": c.created_at.isoformat(),
            }
            for c in calls[:20]
        ],
    }


