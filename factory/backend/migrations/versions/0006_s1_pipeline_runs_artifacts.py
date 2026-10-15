"""s1 pipeline runs, artifacts and content items

Wedge slice S1 File -> Suggestions, schema only (DECISIONS PD-PERSIST, PD-CLIPSELECTION,
PD-RIGHTSEVIDENCE; S1 technical plan revision 6, sections 3 and 21).

New tables: pipeline_runs, artifacts, content_items. Circular references (a run's source artifact,
an artifact's content item) are inline on SQLite and added after the tables elsewhere.

ai_calls gains a third owner, PIPELINE_RUN: ``pipeline_run_id`` (FK, RESTRICT), the NULL-safe
three-branch ``one_owner`` CHECK and ``owner_key``, a STORED column the database generates
('D:<discovery run>' / 'P:<pipeline run>' / 'G:<call id>'), indexed with subject_key. Existing rows
keep their values; their owner_key is computed by the rebuild. The rebuild drops the old ai_calls
table, so it relies on migrations/env.py running SQLite migrations with foreign_keys OFF and a
foreign_key_check before the revision commits (plan G6); otherwise source_scores.ai_call_id
(ON DELETE SET NULL) would be wiped.

Any later batch rebuild of ai_calls must drop owner_key and re-add it with the same Computed(...,
persisted=True) in that batch: Alembic copies a generated column like a plain one and SQLite refuses
"INSERT into generated column" (tests/test_migration_0006.py pins both the failure and the pattern).
On non-SQLite databases the ai_calls change is applied in place (recreate='auto'); PostgreSQL is not
yet tested (plan section 21, step 7).

jobs gets ix_jobs_pipeline_id, created last.

Downgrade is refused while any pipeline run, artifact or content item exists; otherwise it drops
the new tables, the ai_calls columns and the index and restores the two-branch one_owner CHECK.

Revision ID: 0006
Revises: 0005
Create Date: 2026-10-15
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
import factory.backend.database.base


revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None

RIGHTS = "'OWN', 'LICENSED', 'PUBLIC_DOMAIN', 'CREATIVE_COMMONS', 'PARTNER', 'UNKNOWN'"
# Characters trim() removes before a rights text counts as present (one-argument trim() strips spaces only).
BLANK = "' ' || char(9) || char(10) || char(13)"
RIGHTS_COLUMNS = ('rights_class', 'rights_basis', 'rights_evidence_note', 'rights_attested_by',
                  'rights_attested_at', 'rights_version')

ONE_OWNER_0005 = (
    "(owner_scope = 'DISCOVERY_RUN' AND discovery_run_id IS NOT NULL AND account_id IS NOT NULL"
    " AND global_reason IS NULL)"
    " OR (owner_scope = 'GLOBAL' AND discovery_run_id IS NULL AND global_reason IS NOT NULL)"
)
ONE_OWNER_0006 = (
    "(owner_scope = 'DISCOVERY_RUN' AND discovery_run_id IS NOT NULL AND pipeline_run_id IS NULL"
    " AND global_reason IS NULL AND account_id IS NOT NULL)"
    " OR (owner_scope = 'PIPELINE_RUN' AND pipeline_run_id IS NOT NULL AND discovery_run_id IS NULL"
    " AND global_reason IS NULL AND account_id IS NOT NULL)"
    " OR (owner_scope = 'GLOBAL' AND discovery_run_id IS NULL AND pipeline_run_id IS NULL"
    " AND global_reason IS NOT NULL)"
)
OWNER_KEY = (
    "CASE owner_scope WHEN 'DISCOVERY_RUN' THEN 'D:' || discovery_run_id"
    " WHEN 'PIPELINE_RUN' THEN 'P:' || pipeline_run_id ELSE 'G:' || id END"
)

UTC_DT = factory.backend.database.base.UTCDateTime


def _sqlite() -> bool:
    return op.get_bind().dialect.name == 'sqlite'


def upgrade() -> None:
    sqlite = _sqlite()
    # Forward references (a run's source artifact, an artifact's content item): inline on SQLite,
    # where tables may reference tables created later; added after the tables elsewhere.
    run_source_fk = [sa.ForeignKeyConstraint(['source_artifact_id'], ['artifacts.id'],
                                             name=op.f('fk_pipeline_runs_source_artifact_id_artifacts'),
                                             ondelete='RESTRICT')] if sqlite else []
    artifact_item_fk = [sa.ForeignKeyConstraint(['content_item_id'], ['content_items.id'],
                                                name=op.f('fk_artifacts_content_item_id_content_items'),
                                                ondelete='RESTRICT')] if sqlite else []

    op.create_table('pipeline_runs',
    sa.Column('id', sa.String(length=26), nullable=False),
    sa.Column('account_id', sa.String(length=26), nullable=False),
    sa.Column('producer', sa.String(length=16), nullable=False),
    sa.Column('template', sa.String(length=40), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('state', sa.String(length=32), nullable=False),
    sa.Column('paid_ai_estimate_micros', sa.BigInteger(), nullable=True),
    sa.Column('paid_ai_estimate_currency', sa.String(length=3), nullable=True),
    sa.Column('paid_ai_model_ref', sa.String(length=180), nullable=True),
    sa.Column('paid_ai_confirmed_by', sa.String(length=40), nullable=True),
    sa.Column('paid_ai_confirmed_at', UTC_DT(), nullable=True),
    sa.Column('rights_class_snapshot', sa.String(length=20), nullable=False),
    sa.Column('rights_version_snapshot', sa.Integer(), nullable=False),
    sa.Column('outcome_code', sa.String(length=32), nullable=True),
    sa.Column('ranking_used', sa.String(length=16), nullable=True),
    sa.Column('stage', sa.String(length=24), nullable=True),
    sa.Column('current_job_id', sa.String(length=26), nullable=True),
    sa.Column('source_artifact_id', sa.String(length=26), nullable=False),
    sa.Column('source_upload_id', sa.String(length=26), nullable=True),
    sa.Column('config_snapshot', sa.JSON(), nullable=False),
    sa.Column('requested_candidates', sa.Integer(), nullable=False),
    sa.Column('paid_ai_opt_in', sa.Boolean(), nullable=False),
    sa.Column('paid_ai_limit_micros', sa.BigInteger(), nullable=True),
    sa.Column('paid_ai_limit_currency', sa.String(length=3), nullable=True),
    sa.Column('checkpoint', sa.JSON(), nullable=True),
    sa.Column('retry_generation', sa.Integer(), nullable=False),
    sa.Column('stage_timings', sa.JSON(), nullable=False),
    sa.Column('client_request_id', sa.String(length=64), nullable=False),
    sa.Column('client_request_sha256', sa.String(length=64), nullable=False),
    sa.Column('created_by', sa.String(length=40), nullable=False),
    sa.Column('created_at', UTC_DT(), nullable=False),
    sa.Column('started_at', UTC_DT(), nullable=True),
    sa.Column('finished_at', UTC_DT(), nullable=True),
    sa.Column('updated_at', UTC_DT(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.CheckConstraint("ranking_used IS NULL OR ranking_used IN ('DETERMINISTIC', 'AI')", name=op.f('ck_pipeline_runs_ranking_used_known')),
    sa.CheckConstraint(f"rights_class_snapshot IN ({RIGHTS})", name=op.f('ck_pipeline_runs_rights_class_snapshot_known')),
    sa.CheckConstraint("stage IS NULL OR stage IN ('PREPARING', 'TRANSCRIBING', 'FINDING_MOMENTS', 'PREPARING_PREVIEWS', 'QUALITY_CHECKS')", name=op.f('ck_pipeline_runs_stage_known')),
    sa.CheckConstraint("state IN ('QUEUED', 'RUNNING', 'AWAITING_PAID_AI_APPROVAL', 'COMPLETED', 'FAILED', 'CANCELLED')", name=op.f('ck_pipeline_runs_state_known')),
    sa.CheckConstraint('(paid_ai_confirmed_by IS NULL) = (paid_ai_confirmed_at IS NULL)', name=op.f('ck_pipeline_runs_paid_ai_confirmed_together')),
    sa.CheckConstraint('(paid_ai_estimate_micros IS NULL) = (paid_ai_estimate_currency IS NULL)', name=op.f('ck_pipeline_runs_paid_ai_estimate_has_currency')),
    sa.CheckConstraint('(paid_ai_limit_micros IS NULL) = (paid_ai_limit_currency IS NULL)', name=op.f('ck_pipeline_runs_paid_ai_limit_has_currency')),
    sa.CheckConstraint('requested_candidates BETWEEN 3 AND 5', name=op.f('ck_pipeline_runs_requested_candidates_range')),
    sa.CheckConstraint('retry_generation >= 0', name=op.f('ck_pipeline_runs_retry_generation_not_negative')),
    sa.CheckConstraint('rights_version_snapshot >= 1', name=op.f('ck_pipeline_runs_rights_version_snapshot_positive')),
    sa.ForeignKeyConstraint(['account_id'], ['accounts.id'], name=op.f('fk_pipeline_runs_account_id_accounts'), ondelete='RESTRICT'),
    *run_source_fk,
    sa.PrimaryKeyConstraint('id', name=op.f('pk_pipeline_runs')),
    sa.UniqueConstraint('account_id', 'client_request_id', name='uq_pipeline_runs_account_client_request'),
    sa.UniqueConstraint('account_id', 'source_upload_id', name='uq_pipeline_runs_account_source_upload')
    )

    op.create_table('artifacts',
    sa.Column('id', sa.String(length=26), nullable=False),
    sa.Column('account_id', sa.String(length=26), nullable=False),
    sa.Column('pipeline_run_id', sa.String(length=26), nullable=True),
    sa.Column('content_item_id', sa.String(length=26), nullable=True),
    sa.Column('artifact_class', sa.String(length=24), nullable=False),
    sa.Column('state', sa.String(length=16), nullable=False),
    sa.Column('producer_key', sa.String(length=64), nullable=False),
    sa.Column('rel_path', sa.String(length=260), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('size_bytes', sa.BigInteger(), nullable=False),
    sa.Column('media_type', sa.String(length=80), nullable=True),
    sa.Column('time_domain', sa.String(length=8), nullable=True),
    sa.Column('derived_from_id', sa.String(length=26), nullable=True),
    sa.Column('producer', sa.JSON(), nullable=False),
    sa.Column('media_info', sa.JSON(), nullable=True),
    sa.Column('original_name', sa.String(length=255), nullable=True),
    sa.Column('retention_class', sa.String(length=16), nullable=False),
    sa.Column('rights_class', sa.String(length=20), nullable=True),
    sa.Column('rights_basis', sa.Text(), nullable=True),
    sa.Column('rights_evidence_note', sa.Text(), nullable=True),
    sa.Column('rights_attested_by', sa.String(length=40), nullable=True),
    sa.Column('rights_attested_at', UTC_DT(), nullable=True),
    sa.Column('rights_version', sa.Integer(), nullable=True),
    sa.Column('created_at', UTC_DT(), nullable=False),
    sa.Column('updated_at', UTC_DT(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.CheckConstraint("(artifact_class = 'SOURCE_LOCAL') = (pipeline_run_id IS NULL)", name=op.f('ck_artifacts_source_has_no_run')),
    sa.CheckConstraint(f"artifact_class <> 'SOURCE_LOCAL' OR (rights_class IS NOT NULL AND rights_class IN ({RIGHTS}) AND rights_version IS NOT NULL AND rights_version >= 1 AND length(trim(coalesce(rights_attested_by, ''), {BLANK})) > 0 AND rights_attested_at IS NOT NULL)", name=op.f('ck_artifacts_source_rights_attested')),
    sa.CheckConstraint(f"artifact_class <> 'SOURCE_LOCAL' OR coalesce(rights_class, '') = 'UNKNOWN' OR length(trim(coalesce(rights_basis, ''), {BLANK})) > 0", name=op.f('ck_artifacts_source_rights_basis')),
    sa.CheckConstraint(f"artifact_class <> 'SOURCE_LOCAL' OR coalesce(rights_class, '') NOT IN ('LICENSED', 'PUBLIC_DOMAIN', 'CREATIVE_COMMONS', 'PARTNER') OR length(trim(coalesce(rights_evidence_note, ''), {BLANK})) > 0", name=op.f('ck_artifacts_source_rights_evidence')),
    sa.CheckConstraint("artifact_class = 'SOURCE_LOCAL' OR (" + ' AND '.join(f'{c} IS NULL' for c in RIGHTS_COLUMNS) + ")", name=op.f('ck_artifacts_rights_only_on_source')),
    sa.CheckConstraint("artifact_class IN ('SOURCE_LOCAL', 'ASR_AUDIO', 'TRANSCRIPT', 'SCENES', 'CANDIDATE_POOL', 'SUGGESTION_PREVIEW', 'THUMBNAIL')", name=op.f('ck_artifacts_class_known')),
    sa.CheckConstraint("retention_class IN ('KEEP_WITH_RUN', 'CACHE')", name=op.f('ck_artifacts_retention_class_known')),
    sa.CheckConstraint("state IN ('COMPLETE', 'FAILED', 'DELETED')", name=op.f('ck_artifacts_state_known')),
    sa.CheckConstraint("time_domain IS NULL OR time_domain IN ('SOURCE', 'CLIP', 'EDITED', 'FINAL')", name=op.f('ck_artifacts_time_domain_known')),
    sa.ForeignKeyConstraint(['account_id'], ['accounts.id'], name=op.f('fk_artifacts_account_id_accounts'), ondelete='RESTRICT'),
    *artifact_item_fk,
    sa.ForeignKeyConstraint(['derived_from_id'], ['artifacts.id'], name=op.f('fk_artifacts_derived_from_id_artifacts'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['pipeline_run_id'], ['pipeline_runs.id'], name=op.f('fk_artifacts_pipeline_run_id_pipeline_runs'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_artifacts'))
    )
    # Partial unique indexes (plan R6-2, G9): only COMPLETE rows block a producer key or a source sha256.
    op.create_index('uq_artifacts_run_producer', 'artifacts', ['pipeline_run_id', 'producer_key'], unique=True,
                    sqlite_where=sa.text("pipeline_run_id IS NOT NULL AND state = 'COMPLETE'"),
                    postgresql_where=sa.text("pipeline_run_id IS NOT NULL AND state = 'COMPLETE'"))
    op.create_index('uq_artifacts_source_sha256', 'artifacts', ['account_id', 'sha256'], unique=True,
                    sqlite_where=sa.text("artifact_class = 'SOURCE_LOCAL' AND state = 'COMPLETE'"),
                    postgresql_where=sa.text("artifact_class = 'SOURCE_LOCAL' AND state = 'COMPLETE'"))
    op.create_index('uq_artifacts_source_producer_key', 'artifacts', ['producer_key'], unique=True,
                    sqlite_where=sa.text("artifact_class = 'SOURCE_LOCAL'"),
                    postgresql_where=sa.text("artifact_class = 'SOURCE_LOCAL'"))

    op.create_table('content_items',
    sa.Column('id', sa.String(length=26), nullable=False),
    sa.Column('account_id', sa.String(length=26), nullable=False),
    sa.Column('pipeline_run_id', sa.String(length=26), nullable=False),
    sa.Column('rank', sa.Integer(), nullable=False),
    sa.Column('pool_candidate_id', sa.String(length=32), nullable=False),
    sa.Column('source_start_us', sa.BigInteger(), nullable=False),
    sa.Column('source_end_us', sa.BigInteger(), nullable=False),
    sa.Column('transcript_artifact_id', sa.String(length=26), nullable=False),
    sa.Column('label', sa.String(length=200), nullable=False),
    sa.Column('reasons', sa.JSON(), nullable=False),
    sa.Column('order_value', sa.Float(), nullable=False),
    sa.Column('selection_source', sa.String(length=16), nullable=False),
    sa.Column('framing_policy', sa.String(length=16), nullable=False),
    sa.Column('caption_preset_ref', sa.String(length=64), nullable=False),
    sa.Column('review_state', sa.String(length=16), nullable=False),
    sa.Column('preview_state', sa.String(length=16), nullable=False),
    sa.Column('preview_job_id', sa.String(length=26), nullable=True),
    sa.Column('preview_generation', sa.Integer(), nullable=False),
    sa.Column('suggestion_preview_artifact_id', sa.String(length=26), nullable=True),
    sa.Column('suggestion_qa_state', sa.String(length=16), nullable=False),
    sa.Column('suggestion_qa_findings', sa.JSON(), nullable=False),
    sa.Column('rights_class_snapshot', sa.String(length=20), nullable=False),
    sa.Column('rights_version_snapshot', sa.Integer(), nullable=False),
    sa.Column('created_at', UTC_DT(), nullable=False),
    sa.Column('updated_at', UTC_DT(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.CheckConstraint("framing_policy IN ('FIT_BLUR', 'CENTER')", name=op.f('ck_content_items_framing_policy_known')),
    sa.CheckConstraint("preview_state IN ('PENDING', 'RENDERING', 'READY', 'FAILED')", name=op.f('ck_content_items_preview_state_known')),
    sa.CheckConstraint(f"rights_class_snapshot IN ({RIGHTS})", name=op.f('ck_content_items_rights_class_snapshot_known')),
    sa.CheckConstraint("selection_source IN ('DETERMINISTIC', 'AI')", name=op.f('ck_content_items_selection_source_known')),
    sa.CheckConstraint('rights_version_snapshot >= 1', name=op.f('ck_content_items_rights_version_snapshot_positive')),
    sa.ForeignKeyConstraint(['account_id'], ['accounts.id'], name=op.f('fk_content_items_account_id_accounts'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['pipeline_run_id'], ['pipeline_runs.id'], name=op.f('fk_content_items_pipeline_run_id_pipeline_runs'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['suggestion_preview_artifact_id'], ['artifacts.id'], name=op.f('fk_content_items_suggestion_preview_artifact_id_artifacts'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['transcript_artifact_id'], ['artifacts.id'], name=op.f('fk_content_items_transcript_artifact_id_artifacts'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_content_items')),
    sa.UniqueConstraint('pipeline_run_id', 'rank', name='uq_content_items_run_rank')
    )

    if not sqlite:
        op.create_foreign_key(op.f('fk_pipeline_runs_source_artifact_id_artifacts'), 'pipeline_runs', 'artifacts',
                              ['source_artifact_id'], ['id'], ondelete='RESTRICT')
        op.create_foreign_key(op.f('fk_artifacts_content_item_id_content_items'), 'artifacts', 'content_items',
                              ['content_item_id'], ['id'], ondelete='RESTRICT')

    # ai_calls: the PIPELINE_RUN owner. A STORED generated column cannot be added with ALTER TABLE on
    # SQLite, so the table is rebuilt (foreign keys OFF, checked before commit: env.py, plan G6).
    with op.batch_alter_table('ai_calls', schema=None, recreate='always' if sqlite else 'auto') as batch_op:
        batch_op.add_column(sa.Column('pipeline_run_id', sa.String(length=26), nullable=True))
        batch_op.add_column(sa.Column('owner_key', sa.String(length=28),
                                      sa.Computed(OWNER_KEY, persisted=True), nullable=True))
        batch_op.create_foreign_key(batch_op.f('fk_ai_calls_pipeline_run_id_pipeline_runs'), 'pipeline_runs',
                                    ['pipeline_run_id'], ['id'], ondelete='RESTRICT')
        batch_op.drop_constraint(op.f('ck_ai_calls_one_owner'), type_='check')
        batch_op.create_check_constraint(op.f('ck_ai_calls_one_owner'), ONE_OWNER_0006)
        batch_op.create_index('ix_ai_calls_pipeline_run_id', ['pipeline_run_id'], unique=False)
        batch_op.create_index('ix_ai_calls_owner_key_subject_key', ['owner_key', 'subject_key'], unique=False)

    op.create_index('ix_jobs_pipeline_id', 'jobs', ['pipeline_id'], unique=False)    # keep last


def downgrade() -> None:
    bind = op.get_bind()
    counts = {table: bind.execute(sa.text(f'SELECT COUNT(*) FROM {table}')).scalar()
              for table in ('pipeline_runs', 'artifacts', 'content_items')}
    if any(counts.values()):
        raise RuntimeError(
            f"cannot downgrade below 0006: S1 pipeline runs or artifacts exist ({counts}); downgrading would"
            " delete them and their rights attestations")

    op.drop_index('ix_jobs_pipeline_id', table_name='jobs')

    with op.batch_alter_table('ai_calls', schema=None, recreate='always' if _sqlite() else 'auto') as batch_op:
        batch_op.drop_index('ix_ai_calls_owner_key_subject_key')
        batch_op.drop_index('ix_ai_calls_pipeline_run_id')
        batch_op.drop_constraint(op.f('ck_ai_calls_one_owner'), type_='check')
        batch_op.drop_constraint(batch_op.f('fk_ai_calls_pipeline_run_id_pipeline_runs'), type_='foreignkey')
        batch_op.drop_column('owner_key')
        batch_op.drop_column('pipeline_run_id')
        batch_op.create_check_constraint(op.f('ck_ai_calls_one_owner'), ONE_OWNER_0005)

    if not _sqlite():
        op.drop_constraint(op.f('fk_artifacts_content_item_id_content_items'), 'artifacts', type_='foreignkey')
        op.drop_constraint(op.f('fk_pipeline_runs_source_artifact_id_artifacts'), 'pipeline_runs',
                           type_='foreignkey')
    op.drop_table('content_items')
    op.drop_table('artifacts')
    op.drop_table('pipeline_runs')
