"""Bind a recovery marker to an explicitly confirmed private package."""
from alembic import op
import sqlalchemy as sa

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "youtube_package_markers",
        sa.Column("marker", sa.String(37), primary_key=True),
        sa.Column("publication_id", sa.String(26), sa.ForeignKey("publications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("draft_sha256", sa.String(64), nullable=False),
        sa.Column("package_sha256", sa.String(64), nullable=False),
        sa.Column("description_sha256", sa.String(64), nullable=False),
        sa.Column("confirmed", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("publication_id", "generation", "draft_sha256"),
    )
    op.create_index("uq_youtube_confirmed_package", "youtube_package_markers", ["publication_id", "generation"],
                    unique=True, sqlite_where=sa.text("confirmed = 1"), postgresql_where=sa.text("confirmed"))


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM youtube_package_markers WHERE confirmed LIMIT 1")).first():
        raise RuntimeError("Cannot discard an operator-confirmed recovery marker")
    op.drop_table("youtube_package_markers")
