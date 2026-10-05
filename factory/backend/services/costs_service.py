"""Costs from recorded AI calls only (spec §125, "no truthful data -> no number").

* no call today            -> spent is None (the UI shows "—")
* calls with known cost 0  -> spent is 0.0 (a real zero)
* calls with unknown cost  -> counted in unknown_cost_calls; the known part is
  shown and marked partial, never filled in with a guess
"""

from __future__ import annotations

from datetime import datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from factory.backend.core.ids import utcnow
from factory.backend.database.models import AICall


def _call_cost(call: AICall) -> float | None:
    if call.actual_cost_usd is not None:
        return call.actual_cost_usd
    return call.estimated_cost_usd


def day_start_utc(tz_name: str, now: datetime | None = None) -> datetime:
    now = now or utcnow()
    tz = ZoneInfo(tz_name)
    local_midnight = datetime.combine(now.astimezone(tz).date(), time.min, tzinfo=tz)
    return local_midnight.astimezone(ZoneInfo("UTC"))


def summarize_calls(calls: list[AICall]) -> dict[str, Any]:
    known = [c for c in calls if _call_cost(c) is not None]
    return {
        "calls": len(calls),
        "failed_calls": sum(1 for c in calls if not c.success),
        "spent_usd": round(sum(_call_cost(c) or 0.0 for c in known), 6) if known else None,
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
                "estimated_cost_usd": c.estimated_cost_usd, "actual_cost_usd": c.actual_cost_usd,
                "latency_ms": c.latency_ms, "created_at": c.created_at.isoformat(),
            }
            for c in calls[:20]
        ],
    }


