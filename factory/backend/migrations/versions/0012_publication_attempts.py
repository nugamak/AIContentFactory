"""Retain the submission boundary and exact inputs across worker restarts."""
from alembic import op
import sqlalchemy as sa

from factory.backend.database.base import UTCDateTime

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "publication_attempts",
        sa.Column("publication_id", sa.String(26), sa.ForeignKey("publications.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("job_id", sa.String(26), sa.ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("quota_id", sa.String(26), sa.ForeignKey("quota_ledger.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("decision_id", sa.String(26), sa.ForeignKey("review_decisions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("rights_version", sa.Integer(), nullable=False),
        sa.Column("source_artifact_id", sa.String(26), sa.ForeignKey("artifacts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("artifact_id", sa.String(26), sa.ForeignKey("artifacts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("rights_class", sa.String(24), nullable=False),
        sa.Column("channel_id", sa.String(24), nullable=False),
        sa.Column("package_sha256", sa.String(64), nullable=False),
        sa.Column("lease_digest", sa.String(64), nullable=False),
        sa.Column("state", sa.String(24), nullable=False),
        sa.Column("video_id", sa.String(11)),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint("state IN ('SUBMITTING','PUBLISH_STATUS_UNKNOWN','UPLOAD_ACCEPTED')", name="known_state"),
        sa.CheckConstraint("(state = 'UPLOAD_ACCEPTED' AND video_id IS NOT NULL AND length(video_id) = 11) OR "
                           "(state <> 'UPLOAD_ACCEPTED' AND video_id IS NULL)", name="accepted_video"),
        sa.CheckConstraint("generation > 0 AND rights_version > 0 AND size_bytes > 0", name="positive_binding"),
    )


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM publication_attempts LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade while publication attempts exist")
    op.drop_table("publication_attempts")
