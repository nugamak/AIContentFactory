"""Support a whole-composition review alongside transcript edits."""
from alembic import op
import sqlalchemy as sa

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("content_items") as batch:
        batch.drop_constraint(op.f("ck_content_items_selection_source_known"), type_="check")
        batch.create_check_constraint("selection_source_known", "selection_source IN ('DETERMINISTIC', 'AI', 'WHOLE')")
        batch.alter_column("pool_candidate_id", existing_type=sa.String(32), nullable=True)
        batch.alter_column("transcript_artifact_id", existing_type=sa.String(26), nullable=True)
        batch.create_check_constraint(
            "producer_inputs",
            "(selection_source = 'WHOLE' AND pool_candidate_id IS NULL AND transcript_artifact_id IS NULL "
            "AND source_start_us = 0 AND source_end_us = 15000000 AND suggestion_preview_artifact_id IS NULL "
            "AND suggestion_qa_state = 'NOT_RUN') OR (selection_source <> 'WHOLE' "
            "AND pool_candidate_id IS NOT NULL AND transcript_artifact_id IS NOT NULL)")
    with op.batch_alter_table("edit_document_versions") as batch:
        batch.drop_constraint(op.f("ck_edit_document_versions_kind_known"), type_="check")
        batch.create_check_constraint("kind_known", "kind IN ('CLIP_EDIT', 'WHOLE_COMPOSITION')")
        batch.create_check_constraint("whole_has_no_transcript",
                                      "kind <> 'WHOLE_COMPOSITION' OR transcript_artifact_id IS NULL")


def downgrade():
    connection = op.get_bind()
    if connection.execute(sa.text("SELECT 1 FROM content_items WHERE selection_source = 'WHOLE' LIMIT 1")).first():
        raise RuntimeError("Restore a pre-0022 backup to downgrade a database containing whole compositions.")
    with op.batch_alter_table("edit_document_versions") as batch:
        batch.drop_constraint(op.f("ck_edit_document_versions_whole_has_no_transcript"), type_="check")
        batch.drop_constraint(op.f("ck_edit_document_versions_kind_known"), type_="check")
        batch.create_check_constraint("kind_known", "kind IN ('CLIP_EDIT')")
    with op.batch_alter_table("content_items") as batch:
        batch.drop_constraint(op.f("ck_content_items_producer_inputs"), type_="check")
        batch.drop_constraint(op.f("ck_content_items_selection_source_known"), type_="check")
        batch.create_check_constraint("selection_source_known", "selection_source IN ('DETERMINISTIC', 'AI')")
        batch.alter_column("pool_candidate_id", existing_type=sa.String(32), nullable=False)
        batch.alter_column("transcript_artifact_id", existing_type=sa.String(26), nullable=False)
