"""s2.1 edit document versions and review decisions

Wedge slice S2.1 Edit / Review foundation, schema only (DECISIONS S2-EDITDOC-01 .. 08, 19, 22).

New tables: edit_document_versions (immutable EditDocument versions of a ContentItem) and review_decisions (append-only
human decisions). content_items is rebuilt (SQLite: foreign keys OFF, foreign_key_check before the revision commits,
migrations/env.py, plan G6) to gain the two current pointers, the review_state CHECK and the projection CHECK, and the
(id, account_id) parent key. Same-item integrity is structural: every pointer is a composite foreign key onto the
parent's (id, content_item_id) unique key, and versions / decisions reference the item by (id, account_id). artifacts
gets the (id, content_item_id) unique index a decision's subject references; it is created in place, without rebuilding
artifacts (the APPROVAL_RENDER class and that rebuild are S2.2, migration 0008).

Existing content items keep their rows: current_edit_version_id and current_review_decision_id are NULL and review_state
stays NEW (the lazy seed, S2-EDITDOC-04). A row whose review_state is not NEW makes the projection CHECK fail and the
revision roll back.

Downgrade is refused while any edit version or review decision exists, or any content item has left NEW; otherwise it
removes the new tables, the pointers, the CHECKs and the indexes.

Revision ID: 0007
Revises: 0006
Create Date: 2026-10-27
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
import factory.backend.database.base


revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None

UTC_DT = factory.backend.database.base.UTCDateTime
# Characters trim() removes before a note counts as present (as 0006 does for the rights texts).
BLANK = "' ' || char(9) || char(10) || char(13)"
REVIEW_STATES = "'NEW', 'APPROVED', 'REJECTED'"
DECISIONS = "'APPROVED', 'REJECTED', 'CLEARED'"
REASONS = ("'NOT_INTERESTING', 'WEAK_HOOK', 'BAD_START', 'BAD_END', 'DUPLICATE', 'AUDIO_ISSUE', 'VIDEO_ISSUE',"
           " 'CONTENT_MISMATCH', 'RIGHTS_CONCERN', 'OTHER'")


def _sqlite() -> bool:
    return op.get_bind().dialect.name == 'sqlite'


def upgrade() -> None:
    sqlite = _sqlite()

    op.create_table('edit_document_versions',
    sa.Column('id', sa.String(length=26), nullable=False),
    sa.Column('account_id', sa.String(length=26), nullable=False),
    sa.Column('content_item_id', sa.String(length=26), nullable=False),
    sa.Column('version_no', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=24), nullable=False),
    sa.Column('schema', sa.Integer(), nullable=False),
    sa.Column('payload', sa.JSON(), nullable=False),
    sa.Column('payload_sha256', sa.String(length=64), nullable=False),
    sa.Column('source_artifact_id', sa.String(length=26), nullable=False),
    sa.Column('transcript_artifact_id', sa.String(length=26), nullable=True),
    sa.Column('based_on_version_id', sa.String(length=26), nullable=True),
    sa.Column('client_request_id', sa.String(length=64), nullable=True),
    sa.Column('request_sha256', sa.String(length=64), nullable=True),
    sa.Column('created_by', sa.String(length=40), nullable=False),
    sa.Column('created_at', UTC_DT(), nullable=False),
    sa.CheckConstraint('version_no >= 1', name=op.f('ck_edit_document_versions_version_no_positive')),
    sa.CheckConstraint("kind IN ('CLIP_EDIT')", name=op.f('ck_edit_document_versions_kind_known')),
    sa.CheckConstraint("kind <> 'CLIP_EDIT' OR transcript_artifact_id IS NOT NULL",
                       name=op.f('ck_edit_document_versions_clip_edit_has_transcript')),
    sa.CheckConstraint('(client_request_id IS NULL) = (request_sha256 IS NULL)',
                       name=op.f('ck_edit_document_versions_request_identity_together')),
    sa.ForeignKeyConstraint(['account_id'], ['accounts.id'], name=op.f('fk_edit_document_versions_account_id_accounts'),
                            ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['source_artifact_id'], ['artifacts.id'],
                            name=op.f('fk_edit_document_versions_source_artifact_id_artifacts'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['transcript_artifact_id'], ['artifacts.id'],
                            name=op.f('fk_edit_document_versions_transcript_artifact_id_artifacts'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['content_item_id', 'account_id'], ['content_items.id', 'content_items.account_id'],
                            name='fk_edit_document_versions_item_account', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['based_on_version_id', 'content_item_id'],
                            ['edit_document_versions.id', 'edit_document_versions.content_item_id'],
                            name='fk_edit_document_versions_based_on', ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_edit_document_versions')),
    sa.UniqueConstraint('content_item_id', 'version_no', name='uq_edit_document_versions_item_version'),
    sa.UniqueConstraint('content_item_id', 'client_request_id', name='uq_edit_document_versions_item_request'),
    sa.UniqueConstraint('id', 'content_item_id', name='uq_edit_document_versions_id_item')
    )

    op.create_table('review_decisions',
    sa.Column('id', sa.String(length=26), nullable=False),
    sa.Column('account_id', sa.String(length=26), nullable=False),
    sa.Column('content_item_id', sa.String(length=26), nullable=False),
    sa.Column('edit_version_id', sa.String(length=26), nullable=False),
    sa.Column('edit_payload_sha256', sa.String(length=64), nullable=False),
    sa.Column('decision', sa.String(length=16), nullable=False),
    sa.Column('reason_code', sa.String(length=32), nullable=True),
    sa.Column('note', sa.String(length=500), nullable=True),
    sa.Column('subject_artifact_id', sa.String(length=26), nullable=True),
    sa.Column('subject_artifact_sha256', sa.String(length=64), nullable=True),
    sa.Column('decided_by', sa.String(length=40), nullable=False),
    sa.Column('decided_at', UTC_DT(), nullable=False),
    sa.CheckConstraint(f"decision IN ({DECISIONS})", name=op.f('ck_review_decisions_decision_known')),
    sa.CheckConstraint("(decision = 'REJECTED') = (reason_code IS NOT NULL)",
                       name=op.f('ck_review_decisions_reason_iff_rejected')),
    sa.CheckConstraint(f"reason_code IS NULL OR reason_code IN ({REASONS})", name=op.f('ck_review_decisions_reason_known')),
    sa.CheckConstraint(f"coalesce(reason_code, '') <> 'OTHER' OR length(trim(coalesce(note, ''), {BLANK})) > 0",
                       name=op.f('ck_review_decisions_other_needs_note')),
    sa.CheckConstraint('(subject_artifact_id IS NULL) = (subject_artifact_sha256 IS NULL)',
                       name=op.f('ck_review_decisions_subject_together')),
    sa.CheckConstraint("decision <> 'APPROVED' OR subject_artifact_id IS NOT NULL",
                       name=op.f('ck_review_decisions_approved_has_subject')),
    sa.ForeignKeyConstraint(['account_id'], ['accounts.id'], name=op.f('fk_review_decisions_account_id_accounts'),
                            ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['content_item_id', 'account_id'], ['content_items.id', 'content_items.account_id'],
                            name='fk_review_decisions_item_account', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['edit_version_id', 'content_item_id'],
                            ['edit_document_versions.id', 'edit_document_versions.content_item_id'],
                            name='fk_review_decisions_edit_version', ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['subject_artifact_id', 'content_item_id'], ['artifacts.id', 'artifacts.content_item_id'],
                            name='fk_review_decisions_subject_artifact', ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_review_decisions')),
    sa.UniqueConstraint('id', 'content_item_id', name='uq_review_decisions_id_item')
    )
    op.create_index('ix_review_decisions_item_decided', 'review_decisions', ['content_item_id', 'decided_at'],
                    unique=False)

    # The parent key of a decision's same-item subject reference; artifacts is not rebuilt here.
    op.create_index('uq_artifacts_id_content_item', 'artifacts', ['id', 'content_item_id'], unique=True)

    # content_items: the pointers, the review CHECKs and the (id, account_id) parent key. SQLite rebuilds the table
    # (foreign keys OFF, checked before commit: env.py, plan G6); the parent keys above exist before the check runs.
    with op.batch_alter_table('content_items', schema=None, recreate='always' if sqlite else 'auto') as batch_op:
        batch_op.add_column(sa.Column('current_edit_version_id', sa.String(length=26), nullable=True))
        batch_op.add_column(sa.Column('current_review_decision_id', sa.String(length=26), nullable=True))
        batch_op.create_unique_constraint('uq_content_items_id_account', ['id', 'account_id'])
        batch_op.create_check_constraint(op.f('ck_content_items_review_state_known'),
                                         f"review_state IN ({REVIEW_STATES})")
        batch_op.create_check_constraint(op.f('ck_content_items_review_projection'),
                                         "(review_state = 'NEW') = (current_review_decision_id IS NULL)")
        batch_op.create_foreign_key('fk_content_items_current_edit_version', 'edit_document_versions',
                                    ['current_edit_version_id', 'id'], ['id', 'content_item_id'], ondelete='RESTRICT')
        batch_op.create_foreign_key('fk_content_items_current_review_decision', 'review_decisions',
                                    ['current_review_decision_id', 'id'], ['id', 'content_item_id'],
                                    ondelete='RESTRICT')


def downgrade() -> None:
    bind = op.get_bind()
    counts = {
        'edit_document_versions': bind.execute(sa.text('SELECT COUNT(*) FROM edit_document_versions')).scalar(),
        'review_decisions': bind.execute(sa.text('SELECT COUNT(*) FROM review_decisions')).scalar(),
        'reviewed content_items': bind.execute(sa.text(
            "SELECT COUNT(*) FROM content_items WHERE review_state <> 'NEW' OR current_edit_version_id IS NOT NULL"
            " OR current_review_decision_id IS NOT NULL")).scalar(),
    }
    if any(counts.values()):
        raise RuntimeError(
            f"cannot downgrade below 0007: S2 edit versions or review decisions exist ({counts}); downgrading would"
            " delete the review history")

    with op.batch_alter_table('content_items', schema=None, recreate='always' if _sqlite() else 'auto') as batch_op:
        batch_op.drop_constraint('fk_content_items_current_review_decision', type_='foreignkey')
        batch_op.drop_constraint('fk_content_items_current_edit_version', type_='foreignkey')
        batch_op.drop_constraint(op.f('ck_content_items_review_projection'), type_='check')
        batch_op.drop_constraint(op.f('ck_content_items_review_state_known'), type_='check')
        batch_op.drop_constraint('uq_content_items_id_account', type_='unique')
        batch_op.drop_column('current_review_decision_id')
        batch_op.drop_column('current_edit_version_id')

    op.drop_index('uq_artifacts_id_content_item', table_name='artifacts')
    op.drop_index('ix_review_decisions_item_decided', table_name='review_decisions')
    op.drop_table('review_decisions')
    op.drop_table('edit_document_versions')
