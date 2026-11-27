"""Account-owned publishing templates. Already scheduled payloads remain immutable."""
from alembic import op
import sqlalchemy as sa

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "social_templates",
        sa.Column("id", sa.String(26), primary_key=True),
        sa.Column("account_id", sa.String(26), sa.ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("platform", sa.String(12), nullable=False),
        sa.Column("text", sa.String(120), nullable=False),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("archived", sa.Integer(), nullable=False),
        sa.CheckConstraint("version > 0 AND archived IN (0,1)", name="template_version_and_state"),
    )
    op.create_index("uq_social_template_active_name", "social_templates", ["account_id", "platform", "name"],
                    unique=True, sqlite_where=sa.text("archived = 0"), postgresql_where=sa.text("archived = 0"))


def downgrade():
    if op.get_bind().execute(sa.text("SELECT 1 FROM social_templates LIMIT 1")).first():
        raise RuntimeError("Back up the populated publishing template library before downgrade.")
    op.drop_table("social_templates")
