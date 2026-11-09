"""s2.2 approval render artifact class

Wedge slice S2.2A Approval master, schema only (DECISIONS S2.2-MIGRATION, S2-EDITDOC-22).

artifacts gains the APPROVAL_RENDER class. SQLite rebuilds the table (foreign keys OFF, foreign_key_check before the
revision commits, migrations/env.py, plan G6) to replace ck_artifacts_class_known; every other CHECK, every foreign key,
the partial unique indexes (plan G9) and uq_artifacts_id_content_item are recreated unchanged. Nothing else changes:
review_decisions already allows an APPROVED decision with a subject (0007) and content_items is untouched.

Downgrade is refused while any APPROVAL_RENDER artifact exists (a review decision may reference it); otherwise it
rebuilds artifacts with the 0006 class list.

Revision ID: 0008
Revises: 0007
Create Date: 2026-10-27
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None

S1_CLASSES = ("'SOURCE_LOCAL', 'ASR_AUDIO', 'TRANSCRIPT', 'SCENES', 'CANDIDATE_POOL', 'SUGGESTION_PREVIEW',"
              " 'THUMBNAIL'")
CLASSES = S1_CLASSES + ", 'APPROVAL_RENDER'"


def _sqlite() -> bool:
    return op.get_bind().dialect.name == 'sqlite'


def _set_classes(classes: str) -> None:
    with op.batch_alter_table('artifacts', schema=None, recreate='always' if _sqlite() else 'auto') as batch_op:
        batch_op.drop_constraint(op.f('ck_artifacts_class_known'), type_='check')
        batch_op.create_check_constraint(op.f('ck_artifacts_class_known'), f"artifact_class IN ({classes})")


def upgrade() -> None:
    _set_classes(CLASSES)


def downgrade() -> None:
    masters = op.get_bind().execute(sa.text(
        "SELECT COUNT(*) FROM artifacts WHERE artifact_class = 'APPROVAL_RENDER'")).scalar()
    if masters:
        raise RuntimeError(
            f"cannot downgrade below 0008: {masters} APPROVAL_RENDER artifact(s) exist; downgrading would delete"
            " approval masters a review decision may reference")
    _set_classes(S1_CLASSES)
