"""Keep read-only YouTube observations separate from authoritative upload receipts."""
from alembic import op
import sqlalchemy as sa

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    dialect = op.get_bind().dialect.name
    video_chars = ("video_id IS NULL OR (typeof(video_id) = 'text' AND length(CAST(video_id AS BLOB)) = 11 "
                   "AND video_id NOT GLOB '*[^A-Za-z0-9_-]*')" if dialect == "sqlite"
                   else "video_id !~ '[^A-Za-z0-9_-]'")
    op.create_table(
        "youtube_upload_observations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("job_id", sa.String(26), sa.ForeignKey("publication_attempts.job_id", ondelete="RESTRICT"),
                  nullable=False),
        sa.Column("outcome", sa.String(20)),
        sa.Column("video_id", sa.String(11)),
        sa.CheckConstraint("outcome IS NULL OR outcome IN ('VIDEO_CONFIRMED','NO_EVIDENCE','INDETERMINATE')",
                           name="known_outcome"),
        sa.CheckConstraint("(coalesce(outcome, '') = 'VIDEO_CONFIRMED' AND video_id IS NOT NULL AND length(video_id) = 11) OR "
                           "(video_id IS NULL AND (outcome IS NULL OR outcome <> 'VIDEO_CONFIRMED'))",
                           name="observed_video"),
        sa.CheckConstraint(video_chars, name=f"video_id_chars_{dialect}"),
    )
    op.create_index("ix_youtube_upload_observation_job", "youtube_upload_observations", ["job_id", "id"])


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM youtube_upload_observations LIMIT 1")).first():
        raise RuntimeError("Cannot discard a YouTube upload observation")
    op.drop_table("youtube_upload_observations")
