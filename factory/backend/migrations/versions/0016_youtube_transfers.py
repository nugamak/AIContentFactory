"""Journal only new send-capable jobs. Legacy sessions carry no assumed byte offset."""
from alembic import op
import sqlalchemy as sa

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "youtube_transfers",
        sa.Column("job_id", sa.String(26), sa.ForeignKey("publication_attempts.job_id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("acknowledged", sa.BigInteger(), nullable=False),
        sa.Column("dispatched_end", sa.BigInteger(), nullable=False),
        sa.Column("stopped", sa.Boolean(), nullable=False),
        sa.CheckConstraint("acknowledged >= 0 AND dispatched_end >= acknowledged", name="ordered_prefix"),
    )


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM youtube_transfers LIMIT 1")).first():
        raise RuntimeError("Cannot discard a YouTube transfer journal")
    op.drop_table("youtube_transfers")
