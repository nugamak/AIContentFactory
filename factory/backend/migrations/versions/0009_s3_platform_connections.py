"""Account-owned YouTube channel identities for S3-B."""

from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "platform_connections",
        sa.Column("id", sa.String(26), primary_key=True),
        sa.Column("account_id", sa.String(26), sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("platform", sa.String(16), nullable=False),
        sa.Column("channel_id", sa.String(24), nullable=False),
        sa.Column("selected", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("account_id", "platform", "channel_id"),
        sa.CheckConstraint("platform = 'YOUTUBE'", name="youtube_only"),
    )
    op.create_index("uq_platform_connections_selected", "platform_connections", ["account_id", "platform"],
                    unique=True, sqlite_where=sa.text("selected = 1"), postgresql_where=sa.text("selected"))


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM platform_connections LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade while saved platform connections exist")
    op.drop_table("platform_connections")
