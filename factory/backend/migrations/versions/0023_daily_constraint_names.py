"""Give the two account-scoped daily uniqueness constraints distinct names."""
from alembic import op
import sqlalchemy as sa

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None

_TABLE = "social_daily_entries"
_COLUMNS = (("account_id", "day"), ("account_id", "run_id"))
_LEGACY = "uq_social_daily_entries_account_id"
_NAMES = ("uq_social_daily_entries_account_day", "uq_social_daily_entries_account_run")


def _rename(names):
    connection = op.get_bind()
    table = sa.Table(_TABLE, sa.MetaData(), autoload_with=connection)
    keys = [constraint for constraint in table.constraints
            if isinstance(constraint, sa.UniqueConstraint) and tuple(constraint.columns.keys()) in _COLUMNS]
    if {tuple(key.columns.keys()) for key in keys} != set(_COLUMNS):
        raise RuntimeError("Daily entry uniqueness constraints are missing; refusing to rebuild the table")
    # Alembic batch indexes reflected constraints by name. Supplying the two
    # physical keys separately preserves both, even when restoring the old DDL.
    for key in keys:
        table.constraints.remove(key)
    constraints = tuple(sa.UniqueConstraint(*columns, name=op.f(name)) for columns, name in zip(_COLUMNS, names))
    with op.batch_alter_table(_TABLE, copy_from=table, recreate="always", table_args=constraints):
        pass


def upgrade():
    _rename(_NAMES)


def downgrade():
    _rename((_LEGACY, _LEGACY))
