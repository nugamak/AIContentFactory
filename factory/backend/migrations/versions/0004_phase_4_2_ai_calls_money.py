"""phase 4.2 ai calls money

ai_calls.estimated_cost_usd / actual_cost_usd (float USD) become Money
(spec §125A): <name>_micros int64 + <name>_currency ISO 4217, set or NULL
together. Existing values are converted to USD micros:

* NULL stays NULL (unknown); 0.0 becomes 0 USD (a known zero).
* A value is read as the shortest decimal that gives back the same float
  (Python repr, e.g. 0.1 -> "0.1"), multiplied by 1,000,000 and rounded to
  the nearest micro, ties away from zero (ROUND_HALF_UP). Only digits below
  1 micro (USD 0.000001) can be lost.
* A value that is not finite or does not fit int64 stops the migration;
  nothing is guessed.

Downgrade turns USD micros back into float USD (exact for values with at
most 6 decimals) and refuses if any cost is in another currency.

Revision ID: 0004
Revises: 0003
Create Date: 2026-10-05 12:40:00.000000
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from alembic import op
import sqlalchemy as sa


revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None

MICROS_PER_UNIT = 1_000_000
INT64_MIN, INT64_MAX = -(2**63), 2**63 - 1
COSTS = ('estimated_cost', 'actual_cost')


def usd_to_micros(value: float | None) -> int | None:
    if value is None:
        return None
    amount = Decimal(repr(float(value)))
    if not amount.is_finite():
        raise RuntimeError(f"ai_calls holds a cost that is not a number: {value!r}; fix it before upgrading")
    micros = int((amount * MICROS_PER_UNIT).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    if not INT64_MIN <= micros <= INT64_MAX:
        raise RuntimeError(f"ai_calls holds a cost too large for int64 micros: {value!r}")
    return micros


def upgrade() -> None:
    # Convert first: a value that cannot be converted stops the upgrade before the schema changes.
    conn = op.get_bind()
    rows = conn.execute(sa.text(
        "SELECT id, estimated_cost_usd, actual_cost_usd FROM ai_calls"
        " WHERE estimated_cost_usd IS NOT NULL OR actual_cost_usd IS NOT NULL"
    )).all()
    converted = []
    for row in rows:
        values = {'id': row.id}
        for name, usd in zip(COSTS, (row.estimated_cost_usd, row.actual_cost_usd)):
            values[f'{name}_micros'] = usd_to_micros(usd)
            values[f'{name}_currency'] = None if usd is None else 'USD'
        converted.append(values)

    with op.batch_alter_table('ai_calls', schema=None) as batch_op:
        for name in COSTS:
            batch_op.add_column(sa.Column(f'{name}_micros', sa.BigInteger(), nullable=True))
            batch_op.add_column(sa.Column(f'{name}_currency', sa.String(length=3), nullable=True))

    for values in converted:
        conn.execute(sa.text(
            "UPDATE ai_calls SET estimated_cost_micros = :estimated_cost_micros,"
            " estimated_cost_currency = :estimated_cost_currency, actual_cost_micros = :actual_cost_micros,"
            " actual_cost_currency = :actual_cost_currency WHERE id = :id"
        ), values)

    with op.batch_alter_table('ai_calls', schema=None) as batch_op:
        batch_op.drop_column('estimated_cost_usd')
        batch_op.drop_column('actual_cost_usd')
        for name in COSTS:
            batch_op.create_check_constraint(
                op.f(f'ck_ai_calls_{name}_has_currency'), f'({name}_micros IS NULL) = ({name}_currency IS NULL)'
            )


def downgrade() -> None:
    conn = op.get_bind()
    other = conn.execute(sa.text(
        "SELECT COUNT(*) FROM ai_calls WHERE estimated_cost_currency != 'USD' OR actual_cost_currency != 'USD'"
    )).scalar_one()
    if other:
        raise RuntimeError(f"{other} AI call(s) have a cost in a currency other than USD; "
                           "the float USD columns of revision 0003 cannot hold them")

    with op.batch_alter_table('ai_calls', schema=None) as batch_op:
        batch_op.add_column(sa.Column('estimated_cost_usd', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('actual_cost_usd', sa.Float(), nullable=True))

    rows = conn.execute(sa.text(
        "SELECT id, estimated_cost_micros, actual_cost_micros FROM ai_calls"
        " WHERE estimated_cost_micros IS NOT NULL OR actual_cost_micros IS NOT NULL"
    )).all()
    for row in rows:
        conn.execute(sa.text(
            "UPDATE ai_calls SET estimated_cost_usd = :estimated, actual_cost_usd = :actual WHERE id = :id"
        ), {
            'id': row.id,
            'estimated': None if row.estimated_cost_micros is None else row.estimated_cost_micros / MICROS_PER_UNIT,
            'actual': None if row.actual_cost_micros is None else row.actual_cost_micros / MICROS_PER_UNIT,
        })

    with op.batch_alter_table('ai_calls', schema=None) as batch_op:
        for name in COSTS:
            batch_op.drop_constraint(op.f(f'ck_ai_calls_{name}_has_currency'), type_='check')
        for name in COSTS:
            batch_op.drop_column(f'{name}_micros')
            batch_op.drop_column(f'{name}_currency')
