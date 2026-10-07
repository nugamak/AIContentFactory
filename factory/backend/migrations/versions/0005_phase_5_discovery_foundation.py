"""phase 5 discovery foundation

New tables (spec §14A, §18A, §29A; DECISIONS FA-SOURCE, FA-METRICS,
FA-YOUTUBE): discovery_profiles, discovery_runs, sources (factory-wide,
unique on provider + external_id, no account column), discovery_events,
source_metric_snapshots, source_scores, quota_ledger.

ai_calls gains the owning run (FA-RUNOWNER: a DiscoveryRun, or GLOBAL with a
reason), the call state (RESERVED -> SUBMITTING -> SUCCESS / DEFINITE_FAILURE
/ OUTCOME_UNKNOWN, spec §91A) and prompt / schema / request provenance
(FA-PROMPT). Rows written before Phase 5 have no owning run: they become
GLOBAL with the reason "recorded before Phase 5", and their state follows
their success flag. Costs are untouched.

Downgrade drops the discovery tables and the new ai_calls columns; the
discovery data is lost with them, the AI call rows and their costs stay.

Revision ID: 0005
Revises: 0004
Create Date: 2026-10-06 18:24:48.604203
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
import factory.backend.database.base


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None

LEGACY_REASON = 'recorded before Phase 5'


def upgrade() -> None:
    op.create_table('sources',
    sa.Column('id', sa.String(length=26), nullable=False),
    sa.Column('provider', sa.String(length=16), nullable=False),
    sa.Column('external_id', sa.String(length=64), nullable=False),
    sa.Column('canonical_url', sa.String(length=200), nullable=False),
    sa.Column('first_seen_at', factory.backend.database.base.UTCDateTime(), nullable=False),
    sa.Column('metadata_state', sa.String(length=12), nullable=False),
    sa.Column('fetched_at', factory.backend.database.base.UTCDateTime(), nullable=True),
    sa.Column('refresh_due_at', factory.backend.database.base.UTCDateTime(), nullable=True),
    sa.Column('title', sa.String(length=300), nullable=True),
    sa.Column('channel_id', sa.String(length=64), nullable=True),
    sa.Column('channel_title', sa.String(length=200), nullable=True),
    sa.Column('published_at', factory.backend.database.base.UTCDateTime(), nullable=True),
    sa.Column('duration_us', sa.BigInteger(), nullable=True),
    sa.Column('provider_metadata', sa.JSON(), nullable=True),
    sa.Column('rights_status', sa.String(length=20), nullable=False),
    sa.Column('rights_evidence', sa.JSON(), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('created_at', factory.backend.database.base.UTCDateTime(), nullable=False),
    sa.Column('updated_at', factory.backend.database.base.UTCDateTime(), nullable=False),
    sa.CheckConstraint("metadata_state IN ('AVAILABLE', 'UNAVAILABLE', 'PURGED')", name=op.f('ck_sources_metadata_state_known')),
    sa.CheckConstraint("provider IN ('YOUTUBE')", name=op.f('ck_sources_provider_phase5')),
    sa.CheckConstraint("rights_status IN ('OWN', 'LICENSED', 'PUBLIC_DOMAIN', 'CREATIVE_COMMONS', 'PARTNER', 'UNKNOWN')", name=op.f('ck_sources_rights_status_known')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_sources')),
    sa.UniqueConstraint('provider', 'external_id', name=op.f('uq_sources_provider'))
    )
    with op.batch_alter_table('sources', schema=None) as batch_op:
        batch_op.create_index('ix_sources_refresh_due_at', ['refresh_due_at'], unique=False)

    op.create_table('discovery_profiles',
    sa.Column('id', sa.String(length=26), nullable=False),
    sa.Column('account_id', sa.String(length=26), nullable=False),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('intent', sa.String(length=24), nullable=False),
    sa.Column('provider', sa.String(length=16), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('params', sa.JSON(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('created_at', factory.backend.database.base.UTCDateTime(), nullable=False),
    sa.Column('updated_at', factory.backend.database.base.UTCDateTime(), nullable=False),
    sa.CheckConstraint("intent IN ('CLIP_SOURCE')", name=op.f('ck_discovery_profiles_intent_phase5')),
    sa.CheckConstraint("provider IN ('YOUTUBE')", name=op.f('ck_discovery_profiles_provider_phase5')),
    sa.CheckConstraint("status IN ('ACTIVE', 'PAUSED', 'ARCHIVED')", name=op.f('ck_discovery_profiles_status_known')),
    sa.ForeignKeyConstraint(['account_id'], ['accounts.id'], name=op.f('fk_discovery_profiles_account_id_accounts'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_discovery_profiles'))
    )
    with op.batch_alter_table('discovery_profiles', schema=None) as batch_op:
        batch_op.create_index('ix_discovery_profiles_account', ['account_id', 'status'], unique=False)

    op.create_table('discovery_runs',
    sa.Column('id', sa.String(length=26), nullable=False),
    sa.Column('profile_id', sa.String(length=26), nullable=False),
    sa.Column('account_id', sa.String(length=26), nullable=False),
    sa.Column('intent', sa.String(length=24), nullable=False),
    sa.Column('provider', sa.String(length=16), nullable=False),
    sa.Column('trigger', sa.String(length=12), nullable=False),
    sa.Column('requested_by', sa.String(length=40), nullable=False),
    sa.Column('profile_version', sa.Integer(), nullable=False),
    sa.Column('params', sa.JSON(), nullable=False),
    sa.Column('params_sha256', sa.String(length=64), nullable=False),
    sa.Column('data_origin', sa.String(length=12), nullable=False),
    sa.Column('state', sa.String(length=12), nullable=False),
    sa.Column('job_id', sa.String(length=26), nullable=True),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('error_code', sa.String(length=40), nullable=True),
    sa.Column('error_message', sa.String(length=300), nullable=True),
    sa.Column('warnings', sa.JSON(), nullable=False),
    sa.Column('counts', sa.JSON(), nullable=False),
    sa.Column('ranking', sa.JSON(), nullable=True),
    sa.Column('search_checkpoint', sa.JSON(), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('created_at', factory.backend.database.base.UTCDateTime(), nullable=False),
    sa.Column('started_at', factory.backend.database.base.UTCDateTime(), nullable=True),
    sa.Column('finished_at', factory.backend.database.base.UTCDateTime(), nullable=True),
    sa.CheckConstraint("intent IN ('CLIP_SOURCE')", name=op.f('ck_discovery_runs_intent_phase5')),
    sa.CheckConstraint("state IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED', 'CANCELLED')", name=op.f('ck_discovery_runs_state_known')),
    sa.ForeignKeyConstraint(['account_id'], ['accounts.id'], name=op.f('fk_discovery_runs_account_id_accounts'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['profile_id'], ['discovery_profiles.id'], name=op.f('fk_discovery_runs_profile_id_discovery_profiles'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_discovery_runs'))
    )
    with op.batch_alter_table('discovery_runs', schema=None) as batch_op:
        batch_op.create_index('ix_discovery_runs_account_created', ['account_id', 'created_at'], unique=False)
        batch_op.create_index('ix_discovery_runs_profile_created', ['profile_id', 'created_at'], unique=False)

    op.create_table('discovery_events',
    sa.Column('id', sa.String(length=26), nullable=False),
    sa.Column('run_id', sa.String(length=26), nullable=False),
    sa.Column('account_id', sa.String(length=26), nullable=False),
    sa.Column('source_id', sa.String(length=26), nullable=False),
    sa.Column('intent', sa.String(length=24), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('filter_reason', sa.String(length=40), nullable=True),
    sa.Column('matched_queries', sa.JSON(), nullable=False),
    sa.Column('first_query_index', sa.Integer(), nullable=False),
    sa.Column('page_index', sa.Integer(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('created_at', factory.backend.database.base.UTCDateTime(), nullable=False),
    sa.CheckConstraint("intent IN ('CLIP_SOURCE')", name=op.f('ck_discovery_events_intent_phase5')),
    sa.CheckConstraint("status IN ('KEPT', 'FILTERED_OUT', 'UNAVAILABLE')", name=op.f('ck_discovery_events_status_known')),
    sa.ForeignKeyConstraint(['account_id'], ['accounts.id'], name=op.f('fk_discovery_events_account_id_accounts'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['run_id'], ['discovery_runs.id'], name=op.f('fk_discovery_events_run_id_discovery_runs'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['source_id'], ['sources.id'], name=op.f('fk_discovery_events_source_id_sources'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_discovery_events')),
    sa.UniqueConstraint('run_id', 'source_id', name=op.f('uq_discovery_events_run_id'))
    )
    with op.batch_alter_table('discovery_events', schema=None) as batch_op:
        batch_op.create_index('ix_discovery_events_account_source', ['account_id', 'source_id'], unique=False)

    op.create_table('quota_ledger',
    sa.Column('id', sa.String(length=26), nullable=False),
    sa.Column('provider', sa.String(length=16), nullable=False),
    sa.Column('bucket', sa.String(length=16), nullable=False),
    sa.Column('operation', sa.String(length=40), nullable=False),
    sa.Column('units', sa.Integer(), nullable=False),
    sa.Column('quota_day', sa.String(length=10), nullable=False),
    sa.Column('run_id', sa.String(length=26), nullable=True),
    sa.Column('profile_id', sa.String(length=26), nullable=True),
    sa.Column('account_id', sa.String(length=26), nullable=True),
    sa.Column('credential', sa.String(length=16), nullable=False),
    sa.Column('cost_source', sa.String(length=60), nullable=False),
    sa.Column('outcome', sa.String(length=16), nullable=False),
    sa.Column('http_status', sa.Integer(), nullable=True),
    sa.Column('reason', sa.String(length=40), nullable=True),
    sa.Column('created_at', factory.backend.database.base.UTCDateTime(), nullable=False),
    sa.Column('settled_at', factory.backend.database.base.UTCDateTime(), nullable=True),
    sa.CheckConstraint("outcome IN ('RESERVED', 'OK', 'ERROR', 'QUOTA_EXCEEDED', 'NOT_SENT')", name=op.f('ck_quota_ledger_outcome_known')),
    sa.CheckConstraint('units >= 0', name=op.f('ck_quota_ledger_units_not_negative')),
    sa.ForeignKeyConstraint(['run_id'], ['discovery_runs.id'], name=op.f('fk_quota_ledger_run_id_discovery_runs'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_quota_ledger'))
    )
    with op.batch_alter_table('quota_ledger', schema=None) as batch_op:
        batch_op.create_index('ix_quota_ledger_day_bucket', ['provider', 'quota_day', 'bucket'], unique=False)
        batch_op.create_index('ix_quota_ledger_run', ['run_id'], unique=False)

    op.create_table('source_metric_snapshots',
    sa.Column('id', sa.String(length=26), nullable=False),
    sa.Column('source_id', sa.String(length=26), nullable=False),
    sa.Column('provider', sa.String(length=16), nullable=False),
    sa.Column('run_id', sa.String(length=26), nullable=True),
    sa.Column('observed_at', factory.backend.database.base.UTCDateTime(), nullable=False),
    sa.Column('retain_until', factory.backend.database.base.UTCDateTime(), nullable=False),
    sa.Column('views', sa.BigInteger(), nullable=True),
    sa.Column('likes', sa.BigInteger(), nullable=True),
    sa.Column('comments', sa.BigInteger(), nullable=True),
    sa.Column('channel_subscribers', sa.BigInteger(), nullable=True),
    sa.Column('channel_views', sa.BigInteger(), nullable=True),
    sa.Column('channel_videos', sa.BigInteger(), nullable=True),
    sa.Column('provider_metadata', sa.JSON(), nullable=True),
    sa.CheckConstraint('retain_until > observed_at', name=op.f('ck_source_metric_snapshots_retain_after_observed')),
    sa.ForeignKeyConstraint(['run_id'], ['discovery_runs.id'], name=op.f('fk_source_metric_snapshots_run_id_discovery_runs'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['source_id'], ['sources.id'], name=op.f('fk_source_metric_snapshots_source_id_sources'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_source_metric_snapshots'))
    )
    with op.batch_alter_table('source_metric_snapshots', schema=None) as batch_op:
        batch_op.create_index('ix_source_metric_snapshots_retain_until', ['retain_until'], unique=False)
        batch_op.create_index('ix_source_metric_snapshots_source_observed', ['source_id', 'observed_at'], unique=False)

    op.create_table('source_scores',
    sa.Column('id', sa.String(length=26), nullable=False),
    sa.Column('source_id', sa.String(length=26), nullable=False),
    sa.Column('account_id', sa.String(length=26), nullable=True),
    sa.Column('run_id', sa.String(length=26), nullable=True),
    sa.Column('score_kind', sa.String(length=20), nullable=False),
    sa.Column('scorer_version', sa.String(length=40), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('value', sa.Float(), nullable=True),
    sa.Column('unit', sa.String(length=20), nullable=False),
    sa.Column('level', sa.String(length=8), nullable=True),
    sa.Column('reasons', sa.JSON(), nullable=False),
    sa.Column('inputs_ref', sa.String(length=16), nullable=False),
    sa.Column('inputs', sa.JSON(), nullable=True),
    sa.Column('ai_call_id', sa.String(length=26), nullable=True),
    sa.Column('computed_at', factory.backend.database.base.UTCDateTime(), nullable=False),
    sa.Column('expires_at', factory.backend.database.base.UTCDateTime(), nullable=False),
    sa.CheckConstraint("(status = 'OK') = (value IS NOT NULL)", name=op.f('ck_source_scores_value_only_when_ok')),
    sa.CheckConstraint("inputs_ref IN ('METRICS', 'METADATA_ONLY')", name=op.f('ck_source_scores_inputs_ref_known')),
    sa.CheckConstraint("level IS NULL OR level IN ('HIGH', 'MEDIUM', 'LOW')", name=op.f('ck_source_scores_level_known')),
    sa.CheckConstraint("score_kind IN ('CHANNEL_OUTLIER', 'VELOCITY', 'NICHE_RELEVANCE', 'SHORT_POTENTIAL')", name=op.f('ck_source_scores_kind_phase5')),
    sa.CheckConstraint("status IN ('OK', 'INSUFFICIENT_DATA', 'NOT_COMPUTED')", name=op.f('ck_source_scores_status_known')),
    sa.CheckConstraint('expires_at > computed_at', name=op.f('ck_source_scores_expires_after_computed')),
    sa.ForeignKeyConstraint(['account_id'], ['accounts.id'], name=op.f('fk_source_scores_account_id_accounts'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['ai_call_id'], ['ai_calls.id'], name=op.f('fk_source_scores_ai_call_id_ai_calls'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['run_id'], ['discovery_runs.id'], name=op.f('fk_source_scores_run_id_discovery_runs'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['source_id'], ['sources.id'], name=op.f('fk_source_scores_source_id_sources'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_source_scores'))
    )
    with op.batch_alter_table('source_scores', schema=None) as batch_op:
        batch_op.create_index('ix_source_scores_expires_at', ['expires_at'], unique=False)
        batch_op.create_index('ix_source_scores_run_source', ['run_id', 'source_id'], unique=False)

    with op.batch_alter_table('ai_calls', schema=None) as batch_op:
        batch_op.add_column(sa.Column('owner_scope', sa.String(length=16), nullable=True))
        batch_op.add_column(sa.Column('discovery_run_id', sa.String(length=26), nullable=True))
        batch_op.add_column(sa.Column('global_reason', sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column('request_id', sa.String(length=26), nullable=True))
        batch_op.add_column(sa.Column('subject_key', sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column('route_position', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('state', sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column('served_model', sa.String(length=140), nullable=True))
        batch_op.add_column(sa.Column('prompt_id', sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column('prompt_version', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('prompt_sha256', sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column('schema_id', sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column('request_sha256', sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column('output_sha256', sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column('provider_meta', sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('error_message', sa.String(length=300), nullable=True))
        batch_op.add_column(sa.Column('submitted_at', factory.backend.database.base.UTCDateTime(), nullable=True))
        batch_op.add_column(sa.Column('finished_at', factory.backend.database.base.UTCDateTime(), nullable=True))

    op.get_bind().execute(sa.text(
        "UPDATE ai_calls SET owner_scope = 'GLOBAL', global_reason = :reason, route_position = 0,"
        " state = CASE WHEN success THEN 'SUCCESS' ELSE 'DEFINITE_FAILURE' END"
    ), {'reason': LEGACY_REASON})

    with op.batch_alter_table('ai_calls', schema=None) as batch_op:
        batch_op.alter_column('owner_scope', existing_type=sa.String(length=16), nullable=False)
        batch_op.alter_column('route_position', existing_type=sa.Integer(), nullable=False)
        batch_op.alter_column('state', existing_type=sa.String(length=20), nullable=False)
        batch_op.create_index('ix_ai_calls_discovery_run_id', ['discovery_run_id'], unique=False)
        batch_op.create_foreign_key(batch_op.f('fk_ai_calls_discovery_run_id_discovery_runs'), 'discovery_runs', ['discovery_run_id'], ['id'], ondelete='RESTRICT')
        batch_op.create_check_constraint(
            op.f('ck_ai_calls_state_known'),
            "state IN ('RESERVED', 'SUBMITTING', 'SUCCESS', 'DEFINITE_FAILURE', 'OUTCOME_UNKNOWN')")
        batch_op.create_check_constraint(
            op.f('ck_ai_calls_one_owner'),
            "(owner_scope = 'DISCOVERY_RUN' AND discovery_run_id IS NOT NULL AND account_id IS NOT NULL"
            " AND global_reason IS NULL)"
            " OR (owner_scope = 'GLOBAL' AND discovery_run_id IS NULL AND global_reason IS NOT NULL)")



def downgrade() -> None:
    with op.batch_alter_table('ai_calls', schema=None) as batch_op:
        batch_op.drop_constraint(op.f('ck_ai_calls_one_owner'), type_='check')
        batch_op.drop_constraint(op.f('ck_ai_calls_state_known'), type_='check')
        batch_op.drop_constraint(batch_op.f('fk_ai_calls_discovery_run_id_discovery_runs'), type_='foreignkey')
        batch_op.drop_index('ix_ai_calls_discovery_run_id')
        batch_op.drop_column('finished_at')
        batch_op.drop_column('submitted_at')
        batch_op.drop_column('error_message')
        batch_op.drop_column('provider_meta')
        batch_op.drop_column('output_sha256')
        batch_op.drop_column('request_sha256')
        batch_op.drop_column('schema_id')
        batch_op.drop_column('prompt_sha256')
        batch_op.drop_column('prompt_version')
        batch_op.drop_column('prompt_id')
        batch_op.drop_column('served_model')
        batch_op.drop_column('state')
        batch_op.drop_column('route_position')
        batch_op.drop_column('subject_key')
        batch_op.drop_column('request_id')
        batch_op.drop_column('global_reason')
        batch_op.drop_column('discovery_run_id')
        batch_op.drop_column('owner_scope')

    with op.batch_alter_table('source_scores', schema=None) as batch_op:
        batch_op.drop_index('ix_source_scores_run_source')
        batch_op.drop_index('ix_source_scores_expires_at')

    op.drop_table('source_scores')
    with op.batch_alter_table('source_metric_snapshots', schema=None) as batch_op:
        batch_op.drop_index('ix_source_metric_snapshots_source_observed')
        batch_op.drop_index('ix_source_metric_snapshots_retain_until')

    op.drop_table('source_metric_snapshots')
    with op.batch_alter_table('quota_ledger', schema=None) as batch_op:
        batch_op.drop_index('ix_quota_ledger_run')
        batch_op.drop_index('ix_quota_ledger_day_bucket')

    op.drop_table('quota_ledger')
    with op.batch_alter_table('discovery_events', schema=None) as batch_op:
        batch_op.drop_index('ix_discovery_events_account_source')

    op.drop_table('discovery_events')
    with op.batch_alter_table('discovery_runs', schema=None) as batch_op:
        batch_op.drop_index('ix_discovery_runs_profile_created')
        batch_op.drop_index('ix_discovery_runs_account_created')

    op.drop_table('discovery_runs')
    with op.batch_alter_table('discovery_profiles', schema=None) as batch_op:
        batch_op.drop_index('ix_discovery_profiles_account')

    op.drop_table('discovery_profiles')
    with op.batch_alter_table('sources', schema=None) as batch_op:
        batch_op.drop_index('ix_sources_refresh_due_at')

    op.drop_table('sources')
