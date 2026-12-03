"""Retain superseded local attestations when a source is reconfirmed or its rights change."""
from alembic import op
import sqlalchemy as sa

from factory.backend.database.base import UTCDateTime

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "source_rights_history",
        sa.Column("source_artifact_id", sa.String(26), sa.ForeignKey("artifacts.id", ondelete="RESTRICT"),
                  primary_key=True),
        sa.Column("rights_version", sa.Integer(), primary_key=True),
        sa.Column("rights_class", sa.String(20), nullable=False),
        sa.Column("rights_basis", sa.Text()),
        sa.Column("rights_evidence_note", sa.Text()),
        sa.Column("rights_attested_by", sa.String(40), nullable=False),
        sa.Column("rights_attested_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint("rights_version >= 1", name="positive_version"),
        sa.CheckConstraint("rights_class IN ('OWN','LICENSED','PUBLIC_DOMAIN','CREATIVE_COMMONS','PARTNER','UNKNOWN')",
                           name="known_class"),
    )


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM source_rights_history LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade while source rights history exists")
    op.drop_table("source_rights_history")
