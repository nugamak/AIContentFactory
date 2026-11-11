"""Migration 0008 (S2.2A, DECISIONS S2.2-MIGRATION): artifacts gains the APPROVAL_RENDER class and nothing else. The
rebuild keeps every other CHECK, every foreign key, the partial unique indexes and the (id, content_item_id) parent key,
proved on the stored schema and with real DML; review_decisions and content_items are not rebuilt; a downgrade is
refused while an APPROVAL_RENDER row exists and is clean otherwise."""

from __future__ import annotations

import sqlite3

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from review_helpers import completed_run
from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError
from test_migration_0007 import decision_row, version_row
from test_pipeline_prepare import env as _prepare_env

from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.database.base import Base, write_transaction
from factory.backend.database.migrate import alembic_config, current_revision, head_revision
from factory.backend.database.models import ARTIFACT_CLASSES_SQL, Artifact, EditDocumentVersion, ReviewDecision

prepare_env = _prepare_env
ART, EDV, RD = Artifact.__table__, EditDocumentVersion.__table__, ReviewDecision.__table__
S1_CLASSES = ("SOURCE_LOCAL", "ASR_AUDIO", "TRANSCRIPT", "SCENES", "CANDIDATE_POOL", "SUGGESTION_PREVIEW", "THUMBNAIL")
OLD_CHECK = ("CONSTRAINT ck_artifacts_class_known CHECK (artifact_class IN ('SOURCE_LOCAL', 'ASR_AUDIO', 'TRANSCRIPT',"
             " 'SCENES', 'CANDIDATE_POOL', 'SUGGESTION_PREVIEW', 'THUMBNAIL'))")
NEW_CHECK = ("CONSTRAINT ck_artifacts_class_known CHECK (artifact_class IN ('SOURCE_LOCAL', 'ASR_AUDIO', 'TRANSCRIPT',"
             " 'SCENES', 'CANDIDATE_POOL', 'SUGGESTION_PREVIEW', 'THUMBNAIL', 'APPROVAL_RENDER'))")


@pytest.fixture
def db(prepare_env):
    settings, engine, account_id = prepare_env
    run_id, items = completed_run(prepare_env)
    return settings, engine, account_id, run_id, items


def schema(settings) -> dict[tuple[str, str], str]:
    """Every stored schema object: (type, name) -> its SQL (indexes, tables, triggers, views)."""
    con = sqlite3.connect(settings.db_path)
    try:
        return {(t, n): s for t, n, s in con.execute(
            "SELECT type, name, sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%'")}
    finally:
        con.close()


def items_of_ddl(sql: str) -> set[str]:
    """The column and constraint definitions of a CREATE TABLE, ignoring their order and the header line."""
    body = sql[sql.index("(") + 1:sql.rindex(")")]
    return {line.strip().rstrip(",").strip() for line in body.splitlines() if line.strip()}


def foreign_keys(settings, table: str) -> list[tuple]:
    """Each foreign key of ``table`` as its sorted (seq, parent, from, to, on_update, on_delete, match) rows; SQLite's
    own key numbering follows the constraint order in the DDL and is not part of the comparison."""
    con = sqlite3.connect(settings.db_path)
    try:
        rows = con.execute(f"PRAGMA foreign_key_list({table})").fetchall()
    finally:
        con.close()
    keys: dict[int, list[tuple]] = {}
    for fk_id, *rest in rows:
        keys.setdefault(fk_id, []).append(tuple(rest))
    return sorted(tuple(sorted(columns)) for columns in keys.values())


def fk_check(settings) -> list[tuple]:
    con = sqlite3.connect(settings.db_path)
    try:
        return con.execute("PRAGMA foreign_key_check").fetchall()
    finally:
        con.close()


def master_row(run_id: str, item: dict, *, key: str = "m" * 64, state: str = "COMPLETE", **over) -> dict:
    artifact_id, now = new_ulid(), utcnow()
    row = {"id": artifact_id, "account_id": item["account_id"], "pipeline_run_id": run_id, "content_item_id": item["id"],
           "artifact_class": "APPROVAL_RENDER", "state": state, "producer_key": key,
           "rel_path": f"runs/{run_id}/{artifact_id}.mp4", "sha256": "f" * 64, "size_bytes": 10,
           "media_type": "video/mp4", "time_domain": "FINAL", "producer": {"tool": "test"}, "media_info": {},
           "retention_class": "KEEP_WITH_RUN", "created_at": now, "updated_at": now, "version": 1}
    row.update(over)
    return row


def insert_row(engine, table, row):
    with write_transaction(engine) as conn:
        conn.execute(insert(table).values(**row))


def test_the_head_is_0008_and_only_the_class_check_changed(settings):
    settings.ensure_dirs()
    cfg = alembic_config(settings.db_url)
    command.upgrade(cfg, "0007")
    before = schema(settings)
    command.upgrade(cfg, "0008")
    after = schema(settings)
    assert current_revision(settings.db_url) == head_revision(settings.db_url) == "0008"
    assert set(after) == set(before)                                         # no object added or removed
    changed = {k for k in before if before[k] != after[k]}
    assert changed == {("table", "artifacts")}                              # review_decisions, content_items untouched
    old, new = items_of_ddl(before[("table", "artifacts")]), items_of_ddl(after[("table", "artifacts")])
    assert old - new == {OLD_CHECK} and new - old == {NEW_CHECK}            # every other column / CHECK / FK the same
    for name in ("uq_artifacts_run_producer", "uq_artifacts_source_sha256", "uq_artifacts_source_producer_key",
                 "uq_artifacts_id_content_item"):
        assert after[("index", name)] == before[("index", name)]            # the partial predicates kept (G9)
    assert "WHERE pipeline_run_id IS NOT NULL AND state = 'COMPLETE'" in after[("index", "uq_artifacts_run_producer")]
    assert not any(n.startswith("_alembic_tmp") for _t, n in after)
    assert fk_check(settings) == []


def test_every_foreign_key_of_and_onto_artifacts_is_kept(settings):
    settings.ensure_dirs()
    cfg = alembic_config(settings.db_url)
    command.upgrade(cfg, "0007")
    tables = ("artifacts", "pipeline_runs", "content_items", "edit_document_versions", "review_decisions")
    before = {t: foreign_keys(settings, t) for t in tables}
    command.upgrade(cfg, "0008")
    assert {t: foreign_keys(settings, t) for t in tables} == before
    assert len(before["artifacts"]) == 4                                     # account, run, content item, derived
    assert ((0, "content_items", "content_item_id", "id", "NO ACTION", "RESTRICT", "NONE"),) in before["artifacts"]
    assert ((0, "artifacts", "subject_artifact_id", "id", "NO ACTION", "RESTRICT", "NONE"),
            (1, "artifacts", "content_item_id", "content_item_id", "NO ACTION", "RESTRICT", "NONE")) \
        in before["review_decisions"]                                         # the composite same-item subject key


def test_the_models_and_the_migrations_agree(db):
    settings, engine, *_ = db
    with engine.connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata) == []
    assert ARTIFACT_CLASSES_SQL == ", ".join(f"'{c}'" for c in (*S1_CLASSES, "APPROVAL_RENDER"))
    assert NEW_CHECK in items_of_ddl(schema(settings)[("table", "artifacts")])   # compare_metadata skips CHECKs


def test_the_class_check_takes_approval_render_and_every_earlier_class_and_nothing_else(db):
    _settings, engine, _a, run_id, items = db
    for n, cls in enumerate(c for c in S1_CLASSES if c != "SOURCE_LOCAL"):
        insert_row(engine, ART, master_row(run_id, items[0], key=f"{n}" * 64, artifact_class=cls))
    insert_row(engine, ART, master_row(run_id, items[0]))
    with pytest.raises(IntegrityError):
        insert_row(engine, ART, master_row(run_id, items[0], key="u" * 64, artifact_class="PLATFORM_PACKAGE"))
    with pytest.raises(IntegrityError):                                          # a master always has its run
        insert_row(engine, ART, master_row(None, items[0], key="v" * 64))


def test_one_complete_master_per_producer_key_and_a_demoted_one_never_blocks(db):
    _settings, engine, _a, run_id, items = db
    first = master_row(run_id, items[0])
    insert_row(engine, ART, first)
    with pytest.raises(IntegrityError):                                          # the partial unique index
        insert_row(engine, ART, master_row(run_id, items[0]))
    with write_transaction(engine) as conn:
        conn.execute(ART.update().where(ART.c.id == first["id"]).values(state="FAILED"))
    insert_row(engine, ART, master_row(run_id, items[0]))                        # regenerated under the same key


def test_an_approval_names_a_master_of_its_own_item_only(db):
    settings, engine, _a, run_id, items = db
    mine, theirs = master_row(run_id, items[0]), master_row(run_id, items[1], key="n" * 64)
    insert_row(engine, ART, mine)
    insert_row(engine, ART, theirs)
    version = version_row(items[0])
    insert_row(engine, EDV, version)
    with pytest.raises(IntegrityError):                                          # another item's master
        insert_row(engine, RD, decision_row(items[0], version["id"], decision="APPROVED", reason=None,
                                            subject=theirs["id"], sha=theirs["sha256"]))
    insert_row(engine, RD, decision_row(items[0], version["id"], decision="APPROVED", reason=None,
                                        subject=mine["id"], sha=mine["sha256"]))
    with pytest.raises(IntegrityError):                                          # a referenced master stays (RESTRICT)
        with write_transaction(engine) as conn:
            conn.execute(ART.delete().where(ART.c.id == mine["id"]))
    assert fk_check(settings) == []


def test_a_downgrade_is_refused_while_an_approval_render_exists(db):
    settings, engine, _a, run_id, items = db
    insert_row(engine, ART, master_row(run_id, items[0]))
    engine.dispose()
    with pytest.raises(RuntimeError, match="APPROVAL_RENDER artifact"):
        command.downgrade(alembic_config(settings.db_url), "0007")
    assert current_revision(settings.db_url) == "0008"
    with engine.connect() as c:
        assert c.execute(select(ART.c.id).where(ART.c.artifact_class == "APPROVAL_RENDER")).scalars().all()


def test_a_round_trip_without_masters_keeps_every_row_and_the_0007_schema(db):
    settings, engine, _a, _run, items = db
    version = version_row(items[0])
    insert_row(engine, EDV, version)
    insert_row(engine, RD, decision_row(items[0], version["id"]))               # S2.1 rows survive both directions
    with engine.connect() as c:
        rows = {t.name: c.execute(select(t).order_by(t.c.id)).all() for t in (ART, EDV, RD)}
    engine.dispose()
    command.downgrade(alembic_config(settings.db_url), "0007")
    assert current_revision(settings.db_url) == "0007"
    assert OLD_CHECK in items_of_ddl(schema(settings)[("table", "artifacts")])
    assert fk_check(settings) == []
    command.upgrade(alembic_config(settings.db_url), "0008")
    assert current_revision(settings.db_url) == head_revision(settings.db_url)
    with engine.connect() as c:
        assert {t.name: c.execute(select(t).order_by(t.c.id)).all() for t in (ART, EDV, RD)} == rows
    assert fk_check(settings) == []
