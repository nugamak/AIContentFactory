"""Bind bulk schedule confirmation to an actual preview on this Factory instance."""
from alembic import op
import sqlalchemy as sa

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "social_batch_previews",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("submitted_at", sa.DateTime()),
    )


def downgrade():
    if op.get_bind().execute(sa.text("SELECT 1 FROM social_batch_previews WHERE submitted_at IS NOT NULL LIMIT 1")).first():
        raise RuntimeError("Cannot discard the confirmation records of scheduled batches.")
    op.drop_table("social_batch_previews")
