"""Offline social destinations and attempt evidence on the existing business queue."""
import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("social_links",
        sa.Column("id", sa.String(26), primary_key=True),
        sa.Column("account_id", sa.String(26), sa.ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("platform", sa.String(12), nullable=False), sa.Column("external_id", sa.String(160), nullable=False),
        sa.Column("label", sa.String(100), nullable=False), sa.Column("scopes", sa.JSON(), nullable=False),
        sa.Column("auth_state", sa.String(16), nullable=False), sa.Column("version", sa.Integer(), nullable=False),
        sa.UniqueConstraint("account_id", "platform", "external_id"), sa.UniqueConstraint("id", "account_id"),
        sa.CheckConstraint("version > 0 AND auth_state IN ('MOCK_GRANTED','MOCK_REVOKED')", name="mock_grant"))
    op.create_table("social_requests",
        sa.Column("account_id", sa.String(26), sa.ForeignKey("accounts.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("request_id", sa.String(36), primary_key=True), sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("job_ids", sa.JSON(), nullable=False))
    op.create_table("social_reservations",
        sa.Column("account_id", sa.String(26), primary_key=True), sa.Column("connection_id", sa.String(26), primary_key=True),
        sa.Column("item_id", sa.String(26), primary_key=True),
        sa.Column("job_id", sa.String(26), sa.ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.ForeignKeyConstraint(["connection_id", "account_id"], ["social_links.id", "social_links.account_id"]),
        sa.ForeignKeyConstraint(["item_id", "account_id"], ["content_items.id", "content_items.account_id"]))
    op.create_table("social_events",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("job_id", sa.String(26), sa.ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False), sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False), sa.UniqueConstraint("job_id", "kind"))
    op.create_index("ix_social_events_quota", "social_events", ["kind", "at"])


def downgrade():
    for table in ("social_events", "social_requests", "social_reservations", "social_links"):
        if op.get_bind().execute(sa.text(f"SELECT 1 FROM {table} LIMIT 1")).first():
            raise RuntimeError("Cannot remove an in-use Social Hub ledger.")
    for table in ("social_events", "social_reservations", "social_requests", "social_links"):
        op.drop_table(table)
