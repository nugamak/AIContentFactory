"""Allow Instagram references without relaxing the provider allowlist."""
import sqlalchemy as sa
from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None

TABLES = ("sources", "discovery_profiles")


def _replace(old, new, expression):
    for table in TABLES:
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(op.f(f"ck_{table}_{old}"), type_="check")
            batch.create_check_constraint(op.f(f"ck_{table}_{new}"), expression)


def upgrade():
    _replace("provider_phase5", "provider_supported", "provider IN ('YOUTUBE', 'INSTAGRAM')")


def downgrade():
    for table in TABLES:
        if op.get_bind().execute(sa.text(f"SELECT 1 FROM {table} WHERE provider = 'INSTAGRAM' LIMIT 1")).first():
            raise RuntimeError("Cannot discard Instagram provenance")
    _replace("provider_supported", "provider_phase5", "provider IN ('YOUTUBE')")
