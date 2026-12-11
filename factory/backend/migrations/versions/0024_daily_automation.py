"""Store opt-in generation settings on the existing Daily profile."""

import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("social_daily_profiles", sa.Column("automation", sa.JSON(), nullable=True))


def downgrade():
    if op.get_bind().execute(sa.text(
            "SELECT 1 FROM social_daily_profiles WHERE automation IS NOT NULL AND json_type(automation) <> 'null' LIMIT 1"
    )).scalar():
        raise RuntimeError("Cannot discard an active Daily episode configuration")
    op.drop_column("social_daily_profiles", "automation")
