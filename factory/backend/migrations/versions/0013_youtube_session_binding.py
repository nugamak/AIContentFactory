"""Pin the first resumable-session response without storing the private URI in SQLite."""
from alembic import op
import sqlalchemy as sa

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("publication_attempts", sa.Column("session_uri_sha256", sa.String(64), nullable=True))


def downgrade() -> None:
    if op.get_bind().execute(sa.text(
        "SELECT 1 FROM publication_attempts WHERE session_uri_sha256 IS NOT NULL LIMIT 1"
    )).first():
        raise RuntimeError("Cannot discard an original upload session binding")
    op.drop_column("publication_attempts", "session_uri_sha256")
