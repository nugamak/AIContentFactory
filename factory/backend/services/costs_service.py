"""Costs from recorded AI calls only (spec §125, "no truthful data -> no number").

* no call today            -> spent is None (the UI shows "—")
* calls with known cost 0  -> spent is [0 in that currency] (a real zero)
* calls with unknown cost  -> counted in unknown_cost_calls; the known part is
  shown and marked partial, never filled in with a guess

Amounts are Money (spec §125A): integer micros + currency, one total per
currency, never added across currencies.
"""

from __future__ import annotations

from datetime import datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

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


def summarize_calls(calls: list[AICall]) -> dict[str, Any]:
    known = [cost for c in calls if (cost := _call_cost(c)) is not None]
    return {
        "calls": len(calls),
        "failed_calls": sum(1 for c in calls if not c.success),
        "spent": [m.public() for m in totals_by_currency(known)] if known else None,
        "unknown_cost_calls": len(calls) - len(known),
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
                "provider": c.provider, "model": c.model, "role": c.role, "success": c.success,
                "input_tokens": c.input_tokens, "output_tokens": c.output_tokens,
                "estimated_cost": _public(_estimated(c)), "actual_cost": _public(_actual(c)),
                "latency_ms": c.latency_ms, "created_at": c.created_at.isoformat(),
            }
            for c in calls[:20]
        ],
    }


