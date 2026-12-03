"""Persist an explicit local preparation; preserve existing reviews and destinations in place."""
from alembic import op
import sqlalchemy as sa

from factory.backend.database.base import UTCDateTime

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("uq_platform_connections_id_account", "platform_connections", ["id", "account_id"], unique=True)
    op.create_index("uq_review_decisions_id_item_edit", "review_decisions",
                    ["id", "content_item_id", "edit_version_id"], unique=True)
    op.create_table(
        "publications",
        sa.Column("id", sa.String(26), primary_key=True),
        sa.Column("account_id", sa.String(26), nullable=False),
        sa.Column("connection_id", sa.String(26), nullable=False),
        sa.Column("content_item_id", sa.String(26), nullable=False),
        sa.Column("edit_version_id", sa.String(26), nullable=False),
        sa.Column("decision_id", sa.String(26), nullable=False),
        sa.Column("rights_class", sa.String(24), nullable=False),
        sa.Column("rights_version", sa.Integer(), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(24), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("updated_at", UTCDateTime(), nullable=False),
        sa.UniqueConstraint("connection_id", "edit_version_id", name="uq_publications_destination_edit"),
        sa.ForeignKeyConstraint(["connection_id", "account_id"], ["platform_connections.id", "platform_connections.account_id"],
                                name="fk_publications_destination", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["content_item_id", "account_id"], ["content_items.id", "content_items.account_id"],
                                name="fk_publications_item", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["decision_id", "content_item_id", "edit_version_id"],
                                ["review_decisions.id", "review_decisions.content_item_id", "review_decisions.edit_version_id"],
                                name="fk_publications_decision", ondelete="RESTRICT"),
        sa.CheckConstraint("state = 'PREPARED'", name="state_known"),
        sa.CheckConstraint("generation >= 1 AND rights_version >= 1", name="positive_versions"),
        sa.CheckConstraint("rights_class IN ('OWN','LICENSED','CREATIVE_COMMONS','PARTNER','PUBLIC_DOMAIN')",
                           name="resolved_rights"),
    )


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM publications LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade while prepared publications exist")
    op.drop_table("publications")
    op.drop_index("uq_review_decisions_id_item_edit", table_name="review_decisions")
    op.drop_index("uq_platform_connections_id_account", table_name="platform_connections")
