"""Money: integer micro-units plus an ISO 4217 currency, never floats (spec §125A).

None means unknown and 0 a known zero (§122A). Totals are kept per currency;
nothing here converts between currencies.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

MICROS_PER_UNIT = 1_000_000
INT64_MIN, INT64_MAX = -(2**63), 2**63 - 1
CURRENCY_RE = re.compile(r"[A-Z]{3}")


@dataclass(frozen=True)
class Money:
    amount_micros: int
    currency: str

    def __post_init__(self) -> None:
        if isinstance(self.amount_micros, bool) or not isinstance(self.amount_micros, int):
            raise TypeError(f"amount_micros must be an int, got {type(self.amount_micros).__name__}")
        if not INT64_MIN <= self.amount_micros <= INT64_MAX:
            raise ValueError(f"amount_micros out of int64 range: {self.amount_micros}")
        if not isinstance(self.currency, str) or not CURRENCY_RE.fullmatch(self.currency):
            raise ValueError(f"currency must be an ISO 4217 code like 'USD', got {self.currency!r}")

    def public(self) -> dict[str, Any]:
        return {"amount_micros": self.amount_micros, "currency": self.currency}


def stored_money(amount_micros: int | None, currency: str | None) -> Money | None:
    """A stored (amount, currency) pair: both None is unknown; one without the other is an error."""
    if amount_micros is None and currency is None:
        return None
    if amount_micros is None or currency is None:
        raise ValueError(f"money needs both an amount and a currency, got {amount_micros!r} {currency!r}")
    return Money(amount_micros, currency)


def totals_by_currency(amounts: Iterable[Money]) -> list[Money]:
    """One total per currency, sorted by currency. Different currencies are never added together."""
    totals: dict[str, int] = {}
    for m in amounts:
        totals[m.currency] = totals.get(m.currency, 0) + m.amount_micros
    return [Money(totals[c], c) for c in sorted(totals)]
