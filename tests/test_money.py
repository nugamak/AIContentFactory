"""Money (spec §125A) and the ai_calls money migration 0004 (Phase 4.2)."""

from __future__ import annotations

import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.core.money import Money, stored_money, totals_by_currency
from factory.backend.database.base import make_engine
from factory.backend.database.migrate import alembic_config, current_revision, upgrade

# -- the Money value ------------------------------------------------------------------


def test_money_is_integer_micros_with_an_iso_currency():
    assert Money(1_500_000, "USD").public() == {"amount_micros": 1_500_000, "currency": "USD"}
    with pytest.raises(TypeError):
        Money(1.5, "USD")                                   # type: ignore[arg-type]
    with pytest.raises(TypeError):
        Money(True, "USD")                                  # type: ignore[arg-type]
    for bad in ("usd", "US", "USDT", "", "US1", "USD\n"):
        with pytest.raises(ValueError):
            Money(1, bad)
    with pytest.raises(ValueError):
        Money(2**63, "USD")


def test_stored_money_keeps_unknown_apart_from_zero():
    assert stored_money(None, None) is None                 # unknown
    assert stored_money(0, "USD") == Money(0, "USD")        # a known zero
    with pytest.raises(ValueError):
        stored_money(5, None)
    with pytest.raises(ValueError):
        stored_money(None, "USD")


def test_totals_are_kept_per_currency():
    totals = totals_by_currency([Money(1, "USD"), Money(2, "EUR"), Money(3, "USD"), Money(0, "XTS")])
    assert totals == [Money(2, "EUR"), Money(4, "USD"), Money(0, "XTS")]
    assert totals_by_currency([]) == []


# -- migration 0004 ---------------------------------------------------------------------

def at_revision(settings, revision):
    settings.ensure_dirs()
    command.upgrade(alembic_config(settings.db_url), revision)


def insert_call(conn, **costs):
    call_id = new_ulid()
    columns = {r.name for r in conn.execute(text("PRAGMA table_info(ai_calls)"))}
    if "owner_scope" in columns:        # from 0005 on, every call has exactly one owner (FA-RUNOWNER)
        costs = {"owner_scope": "GLOBAL", "global_reason": "test row", "state": "SUCCESS", "route_position": 0,
                 **costs}
    conn.execute(text(
        "INSERT INTO ai_calls (id, provider, model, role, success, created_at, " + ", ".join(costs) + ")"
        " VALUES (:id, 'anymodel', 'ds/deepseek-v4-flash', 'BULK_FILTER', 1, :created_at"
        + "".join(f", :{k}" for k in costs) + ")"
    ), {"id": call_id, "created_at": utcnow().replace(tzinfo=None), **costs})
    return call_id


def rows(engine, columns):
    with engine.connect() as conn:
        return {r.id: tuple(r[1:]) for r in conn.execute(text(f"SELECT id, {columns} FROM ai_calls"))}


# float USD -> (micros, currency); NULL stays unknown and 0.0 stays a known zero.
CASES = [
    (None, None),
    (0.0, (0, "USD")),
    (0.002, (2_000, "USD")),
    (0.1, (100_000, "USD")),                 # read as "0.1", not 0.1000000000000000055...
    (12.5, (12_500_000, "USD")),
    (0.0000005, (1, "USD")),                 # half a micro: ties away from zero
    (0.0000004, (0, "USD")),                 # below half a micro: rounds to a known 0 (the only loss)
    (1.0000015, (1_000_002, "USD")),
    (-0.0000005, (-1, "USD")),               # negative ties also round away from zero
    (-2.75, (-2_750_000, "USD")),
]


def test_upgrade_converts_float_usd_to_micros_and_keeps_null_unknown(settings):
    at_revision(settings, "0003")
    engine = make_engine(settings.db_url)
    try:
        with engine.begin() as conn:
            ids = {insert_call(conn, estimated_cost_usd=usd, actual_cost_usd=usd): usd for usd, _ in CASES}
        at_revision(settings, "0004")
        assert current_revision(settings.db_url) == "0004"
        got = rows(engine, "estimated_cost_micros, estimated_cost_currency, actual_cost_micros, actual_cost_currency")
        expected = dict(CASES)
        for call_id, usd in ids.items():
            want = expected[usd] or (None, None)
            assert got[call_id] == (*want, *want), usd
        with engine.connect() as conn:
            types = {r.name: r.type for r in conn.execute(text("PRAGMA table_info(ai_calls)"))}
            stored = conn.execute(text("SELECT DISTINCT typeof(estimated_cost_micros) FROM ai_calls")).scalars().all()
        assert "estimated_cost_usd" not in types and "actual_cost_usd" not in types
        assert types["estimated_cost_micros"] == "BIGINT" and types["actual_cost_currency"] == "VARCHAR(3)"
        assert set(stored) == {"integer", "null"}                       # no float left
        with engine.connect() as conn:
            indexes = conn.execute(text("SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'ai_calls'"
                                        " AND sql IS NOT NULL")).scalars().all()
        assert indexes == ["ix_ai_calls_created_at"]                    # kept through the table rebuild
    finally:
        engine.dispose()


def test_mixed_rows_convert_each_cost_on_its_own(settings):
    at_revision(settings, "0003")
    engine = make_engine(settings.db_url)
    try:
        with engine.begin() as conn:
            only_estimate = insert_call(conn, estimated_cost_usd=0.25, actual_cost_usd=None)
            only_actual = insert_call(conn, estimated_cost_usd=None, actual_cost_usd=0.0)
        upgrade(settings.db_url)
        got = rows(engine, "estimated_cost_micros, estimated_cost_currency, actual_cost_micros, actual_cost_currency")
        assert got[only_estimate] == (250_000, "USD", None, None)
        assert got[only_actual] == (None, None, 0, "USD")
    finally:
        engine.dispose()


@pytest.mark.parametrize("usd, message", [(float("inf"), "not a number"), (1e300, "too large"), (-1e14, "too large")])
def test_a_cost_that_cannot_be_converted_stops_the_upgrade(settings, usd, message):
    at_revision(settings, "0003")
    engine = make_engine(settings.db_url)
    try:
        with engine.begin() as conn:
            insert_call(conn, estimated_cost_usd=usd, actual_cost_usd=None)
        with pytest.raises(RuntimeError, match=message):
            upgrade(settings.db_url)
        assert current_revision(settings.db_url) == "0003"             # nothing half-applied
        with engine.connect() as conn:
            columns = {r.name for r in conn.execute(text("PRAGMA table_info(ai_calls)"))}
        assert "estimated_cost_usd" in columns and "estimated_cost_micros" not in columns
    finally:
        engine.dispose()


def test_amount_and_currency_are_stored_together(migrated):
    engine = make_engine(migrated.db_url)
    try:
        for costs in ({"estimated_cost_micros": 5}, {"actual_cost_currency": "USD"}):
            with pytest.raises(IntegrityError), engine.begin() as conn:
                insert_call(conn, **costs)
        with engine.begin() as conn:
            insert_call(conn, estimated_cost_micros=5, estimated_cost_currency="EUR")
    finally:
        engine.dispose()


def test_downgrade_restores_float_usd_and_round_trips(settings):
    at_revision(settings, "0003")
    engine = make_engine(settings.db_url)
    exact = [usd for usd, _ in CASES if usd is None or round(usd, 6) == usd]
    try:
        with engine.begin() as conn:
            ids = {insert_call(conn, estimated_cost_usd=usd, actual_cost_usd=usd): usd for usd in exact}
        upgrade(settings.db_url)
        command.downgrade(alembic_config(settings.db_url), "0003")
        back = rows(engine, "estimated_cost_usd, actual_cost_usd")
        assert {call_id: back[call_id] for call_id in ids} == {call_id: (usd, usd) for call_id, usd in ids.items()}
        upgrade(settings.db_url)
        again = rows(engine, "estimated_cost_micros, estimated_cost_currency")
        assert {again[i] for i in ids if ids[i] is not None} == {dict(CASES)[u] for u in exact if u is not None}
    finally:
        engine.dispose()


def test_downgrade_refuses_costs_in_another_currency(migrated):
    engine = make_engine(migrated.db_url)
    try:
        with engine.begin() as conn:
            insert_call(conn, actual_cost_micros=1_000_000, actual_cost_currency="EUR")
        with pytest.raises(RuntimeError, match="other than USD"):
            command.downgrade(alembic_config(migrated.db_url), "0003")
        assert current_revision(migrated.db_url) == "0004"
    finally:
        engine.dispose()
