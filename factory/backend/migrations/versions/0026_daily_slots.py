"""Allow a second opt-in local Daily occurrence without changing existing identities."""
import sqlalchemy as sa
from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None

PROFILE = "social_daily_profiles"
ENTRY = "social_daily_entries"
OLD = "uq_social_daily_entries_account_day"
NEW = "uq_social_daily_entries_account_day_slot"
SLOT = "ck_social_daily_entries_slot_range"


def upgrade():
    with op.batch_alter_table(PROFILE) as batch:
        batch.add_column(sa.Column("second_local_time", sa.String(5)))
        batch.add_column(sa.Column("second_tick_job_id", sa.String(26)))
        batch.create_foreign_key("fk_daily_second_tick", "jobs", ["second_tick_job_id"], ["id"])
    with op.batch_alter_table(ENTRY) as batch:
        batch.add_column(sa.Column("slot", sa.Integer, nullable=False, server_default="1"))
        batch.create_check_constraint(op.f(SLOT), "slot IN (1, 2)")
        batch.drop_constraint(op.f(OLD), type_="unique")
        batch.create_unique_constraint(op.f(NEW), ["account_id", "day", "slot"])


def downgrade():
    db = op.get_bind()
    if db.scalar(sa.text(f"SELECT 1 FROM {ENTRY} WHERE slot <> 1 LIMIT 1")) or db.scalar(
        sa.text(f"SELECT 1 FROM {PROFILE} WHERE second_local_time IS NOT NULL OR second_tick_job_id IS NOT NULL LIMIT 1")
    ):
        raise RuntimeError("Cannot discard a second Daily schedule or its history")
    with op.batch_alter_table(ENTRY) as batch:
        batch.drop_constraint(op.f(NEW), type_="unique")
        batch.drop_constraint(op.f(SLOT), type_="check")
        batch.drop_column("slot")
        batch.create_unique_constraint(op.f(OLD), ["account_id", "day"])
    with op.batch_alter_table(PROFILE) as batch:
        batch.drop_constraint("fk_daily_second_tick", type_="foreignkey")
        batch.drop_column("second_tick_job_id")
        batch.drop_column("second_local_time")
