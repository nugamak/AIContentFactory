"""Pin a daily Creative Library brief and its explicit Review handoff per account."""
from alembic import op
import sqlalchemy as sa

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "social_daily_profiles",
        sa.Column("account_id", sa.String(26), sa.ForeignKey("accounts.id"), primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("plan_id", sa.String(36), nullable=False),
        sa.Column("plan_version", sa.Integer(), nullable=False),
        sa.Column("timezone", sa.String(80), nullable=False),
        sa.Column("local_time", sa.String(5), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("topics", sa.JSON(), nullable=False),
        sa.Column("tick_job_id", sa.String(26), sa.ForeignKey("jobs.id")),
    )
    op.create_table(
        "social_daily_entries",
        sa.Column("id", sa.String(26), primary_key=True),
        sa.Column("account_id", sa.String(26), sa.ForeignKey("accounts.id"), nullable=False),
        sa.Column("day", sa.String(10), nullable=False),
        sa.Column("profile_version", sa.Integer(), nullable=False),
        sa.Column("plan_id", sa.String(36), nullable=False),
        sa.Column("plan_version", sa.Integer(), nullable=False),
        sa.Column("plan_sha256", sa.String(64), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(), nullable=False),
        sa.Column("brief", sa.JSON(), nullable=False),
        sa.Column("job_id", sa.String(26), sa.ForeignKey("jobs.id"), unique=True),
        sa.Column("preview_sha256", sa.String(64)),
        sa.Column("run_id", sa.String(26), sa.ForeignKey("pipeline_runs.id")),
        sa.Column("source_mode", sa.String(16)),
        sa.Column("source_sha256", sa.String(64)),
        sa.Column("master", sa.JSON()),
        sa.UniqueConstraint("account_id", "day", name="uq_social_daily_entries_account_day"),
        sa.UniqueConstraint("account_id", "run_id", name="uq_social_daily_entries_account_run"),
    )


def downgrade():
    for table in ("social_daily_entries", "social_daily_profiles"):
        if op.get_bind().execute(sa.text(f"SELECT 1 FROM {table} LIMIT 1")).first():
            raise RuntimeError("Cannot discard saved daily profiles or scenario history")
    op.drop_table("social_daily_entries")
    op.drop_table("social_daily_profiles")
