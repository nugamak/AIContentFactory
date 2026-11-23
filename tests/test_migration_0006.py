"""Migration 0006 (wedge slice S1, schema only): pipeline_runs, artifacts, content_items, the ai_calls
PIPELINE_RUN owner and ix_jobs_pipeline_id.

Covers DECISIONS PD-PERSIST / PD-CLIPSELECTION / PD-RIGHTSEVIDENCE and the S1 plan (revision 6) items
G6 (FK-safe rebuild), G9 (partial unique predicates), G10 (generated owner_key) and N11 (state width).
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime

import pytest
from alembic import command
from alembic.operations import Operations
from sqlalchemy import event, inspect, select, text
from sqlalchemy.exc import IntegrityError

from factory.backend.core.ids import new_ulid
from factory.backend.database.base import make_engine, make_session_factory
from factory.backend.database.migrate import alembic_config, current_revision, head_revision, upgrade
from factory.backend.database.models import AICall, Artifact, ContentItem, PipelineRun

NOW = datetime(2026, 10, 15, 12, 0, tzinfo=UTC)
NAIVE = NOW.replace(tzinfo=None)
S1_TABLES = {"pipeline_runs", "artifacts", "content_items"}
RIGHTS_CLASSES = ("OWN", "LICENSED", "PUBLIC_DOMAIN", "CREATIVE_COMMONS", "PARTNER", "UNKNOWN")


# -- helpers ------------------------------------------------------------------------------------------


def raw(settings) -> sqlite3.Connection:
    """A plain sqlite3 connection (foreign_keys default OFF): reads the schema as SQLite stores it."""
    return sqlite3.connect(settings.db_path)


def ddl(settings, name: str) -> str | None:
    con = raw(settings)
    try:
        row = con.execute("SELECT sql FROM sqlite_master WHERE name = ?", (name,)).fetchone()
        return row[0] if row else None
    finally:
        con.close()


def ddl_items(sql: str) -> set[str]:
    """The column and constraint definitions of a CREATE TABLE, ignoring their order."""
    body = sql[sql.index("(") + 1:sql.rindex(")")]
    return {line.strip().rstrip(",").strip() for line in body.splitlines() if line.strip()}


def table_names(settings) -> set[str]:
    con = raw(settings)
    try:
        return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    finally:
        con.close()


def at_0005(settings):
    settings.ensure_dirs()
    command.upgrade(alembic_config(settings.db_url), "0005")


def seed_0005(settings) -> dict[str, str]:
    """Discovery data at revision 0005, including a non-NULL source_scores.ai_call_id link."""
    ids = {k: new_ulid() for k in ("account", "profile", "run", "source", "call_run", "call_global", "score")}
    engine = make_engine(settings.db_url)
    try:
        with engine.begin() as c:
            c.execute(text("INSERT INTO accounts (id, slug, name, status, current_version, created_at, updated_at)"
                           " VALUES (:id, 'acc', 'Acc', 'ACTIVE', 1, :t, :t)"), {"id": ids["account"], "t": NAIVE})
            c.execute(text("INSERT INTO discovery_profiles (id, account_id, name, intent, provider, status, params,"
                           " version, created_at, updated_at) VALUES (:id, :a, 'p', 'CLIP_SOURCE', 'YOUTUBE',"
                           " 'ACTIVE', '{}', 1, :t, :t)"), {"id": ids["profile"], "a": ids["account"], "t": NAIVE})
            c.execute(text("INSERT INTO discovery_runs (id, profile_id, account_id, intent, provider, trigger,"
                           " requested_by, profile_version, params, params_sha256, data_origin, state, attempts,"
                           " warnings, counts, version, created_at) VALUES (:id, :p, :a, 'CLIP_SOURCE', 'YOUTUBE',"
                           " 'MANUAL', 'ui', 1, '{}', :h, 'FIXTURE', 'COMPLETED', 1, '[]', '{}', 1, :t)"),
                      {"id": ids["run"], "p": ids["profile"], "a": ids["account"], "h": "0" * 64, "t": NAIVE})
            c.execute(text("INSERT INTO sources (id, provider, external_id, canonical_url, first_seen_at,"
                           " metadata_state, rights_status, version, created_at, updated_at) VALUES (:id,"
                           " 'YOUTUBE', 'vid1', 'https://www.youtube.com/watch?v=vid1', :t, 'AVAILABLE', 'UNKNOWN',"
                           " 1, :t, :t)"), {"id": ids["source"], "t": NAIVE})
            for call_id, scope, run_id, reason in (
                (ids["call_run"], "DISCOVERY_RUN", ids["run"], None),
                (ids["call_global"], "GLOBAL", None, "test row"),
            ):
                c.execute(text("INSERT INTO ai_calls (id, provider, model, role, account_id, owner_scope,"
                               " discovery_run_id, global_reason, route_position, state, success, created_at,"
                               " estimated_cost_micros, estimated_cost_currency) VALUES (:id, 'anymodel', 'm',"
                               " 'BULK_FILTER', :a, :s, :r, :g, 0, 'SUCCESS', 1, :t, 1500, 'USD')"),
                          {"id": call_id, "a": ids["account"], "s": scope, "r": run_id, "g": reason, "t": NAIVE})
            c.execute(text("INSERT INTO source_scores (id, source_id, account_id, run_id, score_kind, scorer_version,"
                           " status, value, unit, reasons, inputs_ref, ai_call_id, computed_at, expires_at) VALUES"
                           " (:id, :s, :a, :r, 'NICHE_RELEVANCE', 'v1', 'OK', 0.5, 'score', '[]', 'METADATA_ONLY',"
                           " :c, :t, :e)"),
                      {"id": ids["score"], "s": ids["source"], "a": ids["account"], "r": ids["run"],
                       "c": ids["call_run"], "t": NAIVE, "e": NAIVE.replace(year=2027)})
    finally:
        engine.dispose()
    return ids


def ai_call_rows(settings) -> list[tuple]:
    con = raw(settings)
    try:
        return con.execute("SELECT id, provider, model, role, account_id, owner_scope, discovery_run_id,"
                           " global_reason, state, success, estimated_cost_micros, estimated_cost_currency"
                           " FROM ai_calls ORDER BY id").fetchall()
    finally:
        con.close()


def score_links(settings) -> list[tuple]:
    con = raw(settings)
    try:
        return con.execute("SELECT id, ai_call_id, run_id, source_id FROM source_scores ORDER BY id").fetchall()
    finally:
        con.close()


@contextmanager
def fail_on_index(name: str):
    """Make the migration fail when it creates index ``name`` (the last step of 0006, after the ai_calls rebuild)."""
    original = Operations.create_index

    def boom(self, index_name, *args, **kwargs):
        if index_name == name:
            raise RuntimeError(f"injected failure at {name}")
        return original(self, index_name, *args, **kwargs)

    Operations.create_index = boom
    try:
        yield
    finally:
        Operations.create_index = original


def source_artifact(account_id: str, *, sha: str | None = None, **over) -> Artifact:
    art_id = new_ulid()
    rights_class = over.get("rights_class", "OWN")
    values = dict(
        id=art_id, account_id=account_id, pipeline_run_id=None, artifact_class="SOURCE_LOCAL", state="COMPLETE",
        producer_key=f"upload:{art_id}", rel_path=f"src/{art_id}.mp4", sha256=sha or new_ulid().ljust(64, "0"),
        size_bytes=1000, producer={"tool": "upload"}, retention_class="KEEP_WITH_RUN",
        rights_class=rights_class, rights_basis=None if rights_class == "UNKNOWN" else "my own recording",
        rights_evidence_note=None if rights_class in ("OWN", "UNKNOWN") else "licence #1",
        rights_attested_by="ui", rights_attested_at=NOW, rights_version=1,
    )
    values.update(over)
    return Artifact(**values)


def pipeline_run(account_id: str, source_id: str, **over) -> PipelineRun:
    values = dict(
        id=new_ulid(), account_id=account_id, producer="CLIPPING", template="LONG_VIDEO_TO_SHORTS", title="t",
        state="QUEUED",
        rights_class_snapshot="OWN", rights_version_snapshot=1, source_artifact_id=source_id,
        source_upload_id=source_id, config_snapshot={}, requested_candidates=3, paid_ai_opt_in=False,
        retry_generation=0, stage_timings={}, client_request_id=new_ulid(), client_request_sha256="0" * 64,
        created_by="ui",
    )
    values.update(over)
    return PipelineRun(**values)


def derived_artifact(account_id: str, run_id: str, *, key: str = "k1", state: str = "COMPLETE", **over) -> Artifact:
    art_id = new_ulid()
    values = dict(
        id=art_id, account_id=account_id, pipeline_run_id=run_id, artifact_class="TRANSCRIPT", state=state,
        producer_key=key, rel_path=f"runs/{run_id}/{art_id}.json", sha256="1" * 64, size_bytes=10,
        producer={"tool": "test"}, retention_class="KEEP_WITH_RUN",
    )
    values.update(over)
    return Artifact(**values)


@pytest.fixture
def s1(migrated):
    """A migrated database with one account; yields (settings, engine, session factory, account id)."""
    engine = make_engine(migrated.db_url)
    account_id = new_ulid()
    with engine.begin() as c:
        c.execute(text("INSERT INTO accounts (id, slug, name, status, current_version, created_at, updated_at)"
                       " VALUES (:id, :s, 'Acc', 'ACTIVE', 1, :t, :t)"), {"id": account_id, "s": "s1acc", "t": NAIVE})
    yield migrated, engine, make_session_factory(engine), account_id
    engine.dispose()


def add(factory, *objs):
    with factory.begin() as s:
        s.add_all(objs)


# -- 1. upgrade, single head, ix_jobs_pipeline_id ------------------------------------------------------


def test_fresh_upgrade_reaches_0006_with_s1_tables_and_job_index(migrated):
    assert current_revision(migrated.db_url) == head_revision(migrated.db_url) == "0010"   # latest head includes local publication preparation
    assert S1_TABLES <= table_names(migrated)
    assert not any(t.startswith("_alembic_tmp") for t in table_names(migrated))
    assert ddl(migrated, "ix_jobs_pipeline_id") == "CREATE INDEX ix_jobs_pipeline_id ON jobs (pipeline_id)"
    engine = make_engine(migrated.db_url)
    try:
        with engine.connect() as c:
            assert c.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1      # runtime connections keep FKs on
            assert c.exec_driver_sql("PRAGMA foreign_key_check").all() == []
    finally:
        engine.dispose()


# -- 2. G6: the ai_calls rebuild keeps every reference and every row ----------------------------------


def test_upgrade_from_0005_keeps_source_score_links_and_ai_calls(settings):
    at_0005(settings)
    ids = seed_0005(settings)
    calls_before, links_before = ai_call_rows(settings), score_links(settings)
    assert links_before[0][1] == ids["call_run"]                        # a non-NULL link exists before
    upgrade(settings.db_url)
    assert current_revision(settings.db_url) == head_revision(settings.db_url)   # through 0006
    assert score_links(settings) == links_before                        # ON DELETE SET NULL never fired
    assert ai_call_rows(settings) == calls_before
    con = raw(settings)
    try:
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
        keys = dict(con.execute("SELECT id, owner_key FROM ai_calls").fetchall())
    finally:
        con.close()
    assert keys == {ids["call_run"]: f"D:{ids['run']}", ids["call_global"]: f"G:{ids['call_global']}"}


# -- 3/4. G6: an injected failure rolls 0006 back completely; the database stays at 0005 ---------------


def test_injected_failure_after_the_rebuild_leaves_0005_intact_and_recoverable(settings):
    at_0005(settings)
    ids = seed_0005(settings)
    ai_ddl, calls, links = ddl(settings, "ai_calls"), ai_call_rows(settings), score_links(settings)
    jobs_ddl = ddl(settings, "jobs")
    with fail_on_index("ix_jobs_pipeline_id"), pytest.raises(RuntimeError, match="injected failure"):
        upgrade(settings.db_url)
    assert current_revision(settings.db_url) == "0005"
    assert not S1_TABLES & table_names(settings)
    assert not any(t.startswith("_alembic_tmp") for t in table_names(settings))
    assert ddl(settings, "ai_calls") == ai_ddl and ddl(settings, "jobs") == jobs_ddl   # no half rebuild
    assert ai_call_rows(settings) == calls and score_links(settings) == links
    con = raw(settings)
    try:
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        con.close()
    upgrade(settings.db_url)                                            # recoverable: a clean retry succeeds
    assert current_revision(settings.db_url) == head_revision(settings.db_url)
    assert score_links(settings) == links and score_links(settings)[0][1] == ids["call_run"]


def test_a_foreign_key_violation_blocks_the_migration_commit(settings):
    at_0005(settings)
    seed_0005(settings)
    con = raw(settings)                                                 # FKs off on a plain connection
    try:
        con.execute("UPDATE source_scores SET ai_call_id = 'ZZZZZZZZZZZZZZZZZZZZZZZZZZ'")
        con.commit()
    finally:
        con.close()
    with pytest.raises(RuntimeError, match="foreign key"):
        upgrade(settings.db_url)
    assert current_revision(settings.db_url) == "0005"
    assert not S1_TABLES & table_names(settings)


# -- 5. G9: the partial unique predicates are exactly as planned and survive a round trip -------------


PRODUCER_IDX = ("CREATE UNIQUE INDEX uq_artifacts_run_producer ON artifacts (pipeline_run_id, producer_key)"
                " WHERE pipeline_run_id IS NOT NULL AND state = 'COMPLETE'")
SOURCE_SHA_IDX = ("CREATE UNIQUE INDEX uq_artifacts_source_sha256 ON artifacts (account_id, sha256)"
                  " WHERE artifact_class = 'SOURCE_LOCAL' AND state = 'COMPLETE'")
SOURCE_KEY_IDX = ("CREATE UNIQUE INDEX uq_artifacts_source_producer_key ON artifacts (producer_key)"
                  " WHERE artifact_class = 'SOURCE_LOCAL'")


def test_partial_unique_indexes_keep_their_predicates_after_upgrade_and_round_trip(migrated):
    def check():
        assert ddl(migrated, "uq_artifacts_run_producer") == PRODUCER_IDX
        assert ddl(migrated, "uq_artifacts_source_sha256") == SOURCE_SHA_IDX
        assert ddl(migrated, "uq_artifacts_source_producer_key") == SOURCE_KEY_IDX
        engine = make_engine(migrated.db_url)
        try:
            with engine.connect() as c:
                found = {i["name"]: i for i in inspect(c).get_indexes("artifacts")}
        finally:
            engine.dispose()
        for name in ("uq_artifacts_run_producer", "uq_artifacts_source_sha256", "uq_artifacts_source_producer_key"):
            assert found[name]["unique"]
        # none of them may come back as a full UNIQUE constraint
        con = raw(migrated)
        try:
            table_sql = con.execute("SELECT sql FROM sqlite_master WHERE name = 'artifacts'").fetchone()[0]
        finally:
            con.close()
        assert "UNIQUE (pipeline_run_id, producer_key)" not in table_sql
        assert "UNIQUE (account_id, sha256)" not in table_sql

    check()
    command.downgrade(alembic_config(migrated.db_url), "0005")
    upgrade(migrated.db_url)
    check()


# -- 6/7. source_upload_id: NULL allowed many times, non-NULL unique per account -----------------------


def test_source_upload_id_is_nullable_and_unique_per_account(s1):
    settings, engine, factory, account_id = s1
    src = source_artifact(account_id)
    add(factory, src)
    add(factory, pipeline_run(account_id, src.id, source_upload_id=None),
        pipeline_run(account_id, src.id, source_upload_id=None))         # future re-runs without an upload
    add(factory, pipeline_run(account_id, src.id, source_upload_id="U" * 26))
    with pytest.raises(IntegrityError):
        add(factory, pipeline_run(account_id, src.id, source_upload_id="U" * 26))
    other = new_ulid()
    with engine.begin() as c:
        c.execute(text("INSERT INTO accounts (id, slug, name, status, current_version, created_at, updated_at)"
                       " VALUES (:id, 'other', 'Other', 'ACTIVE', 1, :t, :t)"), {"id": other, "t": NAIVE})
    src2 = source_artifact(other)
    add(factory, src2)
    add(factory, pipeline_run(other, src2.id, source_upload_id="U" * 26))   # another account: allowed
    with factory() as s:
        assert s.scalar(select(PipelineRun).where(PipelineRun.source_upload_id.is_(None)).limit(1)) is not None
    uniques = {u["name"]: u["column_names"] for u in inspect(engine).get_unique_constraints("pipeline_runs")}
    assert uniques["uq_pipeline_runs_account_source_upload"] == ["account_id", "source_upload_id"]
    assert uniques["uq_pipeline_runs_account_client_request"] == ["account_id", "client_request_id"]


def test_client_request_id_is_unique_per_account(s1):
    _settings, _engine, factory, account_id = s1
    src = source_artifact(account_id)
    add(factory, src)
    add(factory, pipeline_run(account_id, src.id, client_request_id="req-1", source_upload_id=None))
    with pytest.raises(IntegrityError):
        add(factory, pipeline_run(account_id, src.id, client_request_id="req-1", source_upload_id=None))


# -- 8/9. producer uniqueness applies to COMPLETE rows only -------------------------------------------


def test_producer_key_is_unique_only_among_complete_rows_of_a_run(s1):
    _settings, _engine, factory, account_id = s1
    src = source_artifact(account_id)
    run = pipeline_run(account_id, src.id)
    add(factory, src)
    add(factory, run)
    add(factory, derived_artifact(account_id, run.id, state="FAILED"),
        derived_artifact(account_id, run.id, state="DELETED"),
        derived_artifact(account_id, run.id, state="FAILED"))            # retries after FAILED / DELETED rows
    add(factory, derived_artifact(account_id, run.id, state="COMPLETE"))
    with pytest.raises(IntegrityError):
        add(factory, derived_artifact(account_id, run.id, state="COMPLETE"))
    run2 = pipeline_run(account_id, src.id, source_upload_id=None)
    add(factory, run2)
    add(factory, derived_artifact(account_id, run2.id, state="COMPLETE"))   # no cross-run collision


def test_source_sha256_is_unique_per_account_among_complete_sources(s1):
    _settings, _engine, factory, account_id = s1
    add(factory, source_artifact(account_id, sha="a" * 64))
    with pytest.raises(IntegrityError):
        add(factory, source_artifact(account_id, sha="a" * 64))
    add(factory, source_artifact(account_id, sha="a" * 64, state="FAILED"))    # only COMPLETE sources count


def test_source_and_run_ownership_check(s1):
    _settings, _engine, factory, account_id = s1
    src = source_artifact(account_id)
    run = pipeline_run(account_id, src.id)
    add(factory, src)
    add(factory, run)
    with pytest.raises(IntegrityError):                                # a source never belongs to a run
        add(factory, source_artifact(account_id, pipeline_run_id=run.id))
    with pytest.raises(IntegrityError):                                # a derived artifact always does
        add(factory, derived_artifact(account_id, None))  # type: ignore[arg-type]


# -- 10/11/12. G10: owner_key is generated by SQLite; the ORM never writes it ------------------------


def test_orm_inserts_never_write_owner_key_and_sqlite_generates_it(s1):
    settings, engine, factory, account_id = s1
    src = source_artifact(account_id)
    run = pipeline_run(account_id, src.id)
    add(factory, src)
    add(factory, run)
    seen: list[str] = []

    @event.listens_for(engine, "before_cursor_execute")
    def capture(_conn, _cursor, statement, *_args):
        if statement.lstrip().upper().startswith("INSERT INTO AI_CALLS"):
            seen.append(statement)

    try:
        with factory.begin() as s:
            pipe = AICall(owner_scope="PIPELINE_RUN", pipeline_run_id=run.id, account_id=account_id,
                          provider="anymodel", model="m", role="CLIP_SELECTION", success=True, created_at=NOW)
            glob = AICall(global_reason="test row", provider="anymodel", model="m", role="BULK_FILTER",
                          success=True, created_at=NOW)
            s.add_all([pipe, glob])
    finally:
        event.remove(engine, "before_cursor_execute", capture)
    # the column list of every INSERT omits owner_key; it is only read back (RETURNING owner_key)
    assert seen and all("owner_key" not in sql.split(") VALUES")[0] for sql in seen)
    with factory() as s:
        assert s.get(AICall, pipe.id).owner_key == f"P:{run.id}"
        assert s.get(AICall, glob.id).owner_key == f"G:{glob.id}"
    with pytest.raises(Exception):                                     # read-only in the database too
        with engine.begin() as c:
            c.execute(text("UPDATE ai_calls SET owner_key = 'X' WHERE id = :id"), {"id": glob.id})


def test_discovery_ai_call_orm_insert_still_works(settings):
    at_0005(settings)
    ids = seed_0005(settings)
    upgrade(settings.db_url)
    engine = make_engine(settings.db_url)
    try:
        factory = make_session_factory(engine)
        with factory.begin() as s:
            call = AICall(owner_scope="DISCOVERY_RUN", discovery_run_id=ids["run"], account_id=ids["account"],
                          provider="anymodel", model="m", role="BULK_FILTER", success=True, created_at=NOW,
                          state="RESERVED", estimated_cost_micros=10, estimated_cost_currency="USD")
            s.add(call)
        with factory() as s:
            assert s.get(AICall, call.id).owner_key == f"D:{ids['run']}"
    finally:
        engine.dispose()


OWNER_CASES = [
    # (owner_scope, discovery_run, pipeline_run, account, global_reason, valid)
    ("DISCOVERY_RUN", True, False, True, False, True),
    ("PIPELINE_RUN", False, True, True, False, True),
    ("GLOBAL", False, False, False, True, True),
    ("GLOBAL", False, False, True, True, True),                         # a GLOBAL call may name its account
    ("DISCOVERY_RUN", True, True, True, False, False),
    ("DISCOVERY_RUN", False, False, True, False, False),
    ("DISCOVERY_RUN", True, False, False, False, False),
    ("DISCOVERY_RUN", True, False, True, True, False),
    ("PIPELINE_RUN", True, True, True, False, False),
    ("PIPELINE_RUN", False, False, True, False, False),
    ("PIPELINE_RUN", False, True, False, False, False),
    ("PIPELINE_RUN", False, True, True, True, False),
    ("GLOBAL", True, False, True, True, False),
    ("GLOBAL", False, True, True, True, False),
    ("GLOBAL", False, False, True, False, False),
    ("SOMETHING_ELSE", False, False, True, True, False),
    ("SOMETHING_ELSE", False, True, True, False, False),
]


@pytest.mark.parametrize("scope,disc,pipe,acct,reason,valid", OWNER_CASES)
def test_one_owner_matrix(settings, scope, disc, pipe, acct, reason, valid):
    at_0005(settings)
    ids = seed_0005(settings)
    upgrade(settings.db_url)
    engine = make_engine(settings.db_url)
    try:
        factory = make_session_factory(engine)
        src = source_artifact(ids["account"])
        run = pipeline_run(ids["account"], src.id)
        add(factory, src)
        add(factory, run)
        call = AICall(owner_scope=scope, discovery_run_id=ids["run"] if disc else None,
                      pipeline_run_id=run.id if pipe else None, account_id=ids["account"] if acct else None,
                      global_reason="why" if reason else None, provider="anymodel", model="m", role="BULK_FILTER",
                      success=True, created_at=NOW)
        if valid:
            add(factory, call)
        else:
            with pytest.raises(IntegrityError, match="one_owner"):
                add(factory, call)
    finally:
        engine.dispose()


# -- G10 follow-up: a later batch rebuild of ai_calls (S1.5 will change the table again) ----------------


OWNER_KEY_SQL = ("CASE owner_scope WHEN 'DISCOVERY_RUN' THEN 'D:' || discovery_run_id"
                 " WHEN 'PIPELINE_RUN' THEN 'P:' || pipeline_run_id ELSE 'G:' || id END")


def rebuild_ai_calls(settings, *, keep_owner_key_pattern: bool) -> None:
    """Run one batch rebuild of ai_calls the way a later migration would (FKs off before BEGIN, checked)."""
    import sqlalchemy as sa
    from alembic.migration import MigrationContext

    engine = make_engine(settings.db_url)
    try:
        with engine.connect() as conn:
            conn.connection.driver_connection.execute("PRAGMA foreign_keys=OFF")
            ctx = MigrationContext.configure(conn, opts={"render_as_batch": True})
            with conn.begin():
                with Operations(ctx).batch_alter_table("ai_calls", recreate="always") as batch:
                    if keep_owner_key_pattern:          # the required pattern (models.AICall.owner_key)
                        batch.drop_index("ix_ai_calls_owner_key_subject_key")
                        batch.drop_column("owner_key")
                        batch.add_column(sa.Column("owner_key", sa.String(28),
                                                   sa.Computed(OWNER_KEY_SQL, persisted=True), nullable=True))
                        batch.create_index("ix_ai_calls_owner_key_subject_key", ["owner_key", "subject_key"])
                assert conn.exec_driver_sql("PRAGMA foreign_key_check").all() == []
            conn.connection.driver_connection.execute("PRAGMA foreign_keys=ON")
    finally:
        engine.dispose()


def test_a_later_ai_calls_rebuild_must_recreate_the_generated_owner_key(settings):
    at_0005(settings)
    seed_0005(settings)
    upgrade(settings.db_url)
    con = raw(settings)
    try:
        keys = con.execute("SELECT id, owner_key FROM ai_calls ORDER BY id").fetchall()
    finally:
        con.close()
    links, before_ddl = score_links(settings), ddl(settings, "ai_calls")
    with pytest.raises(Exception, match="generated column"):        # a plain rebuild fails, and rolls back
        rebuild_ai_calls(settings, keep_owner_key_pattern=False)
    assert ddl(settings, "ai_calls") == before_ddl and score_links(settings) == links
    rebuild_ai_calls(settings, keep_owner_key_pattern=True)          # drop + re-add in the same batch works
    con = raw(settings)
    try:
        assert con.execute("SELECT id, owner_key FROM ai_calls ORDER BY id").fetchall() == keys
    finally:
        con.close()
    assert "GENERATED ALWAYS AS" in ddl(settings, "ai_calls") and "STORED" in ddl(settings, "ai_calls")
    assert ddl(settings, "ix_ai_calls_owner_key_subject_key") is not None
    assert score_links(settings) == links


# -- 13. rights CHECK matrix (PD-RIGHTSEVIDENCE), NULL-safe ------------------------------------------


@pytest.mark.parametrize("rights_class", RIGHTS_CLASSES)
def test_rights_matrix_valid_minimal_attestation(s1, rights_class):
    _settings, _engine, factory, account_id = s1
    add(factory, source_artifact(account_id, rights_class=rights_class))


@pytest.mark.parametrize("over", [
    {"rights_class": None},
    {"rights_class": "MAYBE"},
    {"rights_version": None},
    {"rights_version": 0},
    {"rights_attested_by": None},
    {"rights_attested_at": None},
    {"rights_basis": None},                                            # OWN needs a basis
    {"rights_basis": "   "},                                           # whitespace is not a basis
    {"rights_basis": "\t"},                                            # nor are tabs or line breaks
    {"rights_basis": " \r\n "},
    {"rights_attested_by": ""},
    {"rights_attested_by": "\t"},
])
def test_rights_matrix_rejects_incomplete_own_attestation(s1, over):
    _settings, _engine, factory, account_id = s1
    with pytest.raises(IntegrityError):
        add(factory, source_artifact(account_id, **{"rights_class": "OWN", **over}))


@pytest.mark.parametrize("rights_class", ["LICENSED", "PUBLIC_DOMAIN", "CREATIVE_COMMONS", "PARTNER"])
@pytest.mark.parametrize("note", [None, "", "  ", "\t", "\n", " \r\n\t "])
def test_rights_matrix_requires_evidence_for_external_classes(s1, rights_class, note):
    _settings, _engine, factory, account_id = s1
    with pytest.raises(IntegrityError):
        add(factory, source_artifact(account_id, rights_class=rights_class, rights_evidence_note=note))


def test_rights_matrix_unknown_needs_no_basis_and_own_no_evidence(s1):
    _settings, _engine, factory, account_id = s1
    add(factory, source_artifact(account_id, rights_class="UNKNOWN", rights_basis=None, rights_evidence_note=None))
    add(factory, source_artifact(account_id, rights_class="OWN", rights_evidence_note=None))


@pytest.mark.parametrize("column,value", [
    ("rights_class", "OWN"), ("rights_basis", "x"), ("rights_evidence_note", "x"),
    ("rights_attested_by", "ui"), ("rights_attested_at", NOW), ("rights_version", 1),
])
def test_rights_columns_only_on_sources(s1, column, value):
    _settings, _engine, factory, account_id = s1
    src = source_artifact(account_id)
    run = pipeline_run(account_id, src.id)
    add(factory, src)
    add(factory, run)
    with pytest.raises(IntegrityError):
        add(factory, derived_artifact(account_id, run.id, **{column: value}))


def test_run_and_item_rights_snapshots_use_the_six_classes(s1):
    _settings, _engine, factory, account_id = s1
    src = source_artifact(account_id)
    add(factory, src)
    with pytest.raises(IntegrityError):
        add(factory, pipeline_run(account_id, src.id, rights_class_snapshot="MAYBE"))
    with pytest.raises(IntegrityError):
        add(factory, pipeline_run(account_id, src.id, rights_version_snapshot=0))


# -- 14. N11: state width ----------------------------------------------------------------------------


def test_every_approved_run_state_fits_and_unknown_states_are_refused(s1):
    settings, engine, factory, account_id = s1
    src = source_artifact(account_id)
    add(factory, src)
    states = ("QUEUED", "RUNNING", "AWAITING_PAID_AI_APPROVAL", "COMPLETED", "FAILED", "CANCELLED")
    runs = [pipeline_run(account_id, src.id, state=st, source_upload_id=None) for st in states]
    add(factory, *runs)
    with factory() as s:
        assert {s.get(PipelineRun, r.id).state for r in runs} == set(states)
    width = next(c["type"].length for c in inspect(engine).get_columns("pipeline_runs") if c["name"] == "state")
    assert width >= len("AWAITING_PAID_AI_APPROVAL") == 25
    assert PipelineRun.__table__.c.state.type.length == width
    with pytest.raises(IntegrityError):
        add(factory, pipeline_run(account_id, src.id, state="PAUSED", source_upload_id=None))


# -- content_items -----------------------------------------------------------------------------------


def test_content_item_rank_is_unique_per_run(s1):
    _settings, _engine, factory, account_id = s1
    src = source_artifact(account_id)
    run = pipeline_run(account_id, src.id)
    add(factory, src)
    add(factory, run)
    transcript = derived_artifact(account_id, run.id)
    add(factory, transcript)

    def item(rank):
        return ContentItem(account_id=account_id, pipeline_run_id=run.id, rank=rank, pool_candidate_id="c1",
                           source_start_us=0, source_end_us=30_000_000, transcript_artifact_id=transcript.id,
                           label="l", reasons=[], order_value=0.5, selection_source="DETERMINISTIC",
                           framing_policy="FIT_BLUR", caption_preset_ref="v1:default", review_state="NEW",
                           preview_state="PENDING", preview_generation=0, suggestion_qa_state="PENDING",
                           suggestion_qa_findings=[], rights_class_snapshot="OWN", rights_version_snapshot=1)

    add(factory, item(1), item(2))
    with pytest.raises(IntegrityError):
        add(factory, item(1))


# -- 16/17. downgrade --------------------------------------------------------------------------------


def test_clean_downgrade_restores_the_0005_ai_calls_table_and_keeps_links(settings):
    at_0005(settings)
    seed_0005(settings)
    ai_ddl, calls, links = ddl(settings, "ai_calls"), ai_call_rows(settings), score_links(settings)
    upgrade(settings.db_url)
    command.downgrade(alembic_config(settings.db_url), "0005")
    assert current_revision(settings.db_url) == "0005"
    assert not S1_TABLES & table_names(settings)
    assert ddl(settings, "ix_jobs_pipeline_id") is None
    assert ddl_items(ddl(settings, "ai_calls")) == ddl_items(ai_ddl)     # same columns and constraints
    assert ai_call_rows(settings) == calls and score_links(settings) == links
    con = raw(settings)
    try:
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        con.close()
    upgrade(settings.db_url)
    assert current_revision(settings.db_url) == head_revision(settings.db_url)


def test_downgrade_is_refused_while_s1_rows_exist(s1):
    settings, engine, factory, account_id = s1
    src = source_artifact(account_id)
    add(factory, src)
    engine.dispose()
    with pytest.raises(RuntimeError, match="pipeline runs or artifacts"):
        command.downgrade(alembic_config(settings.db_url), "0005")
    assert current_revision(settings.db_url) == "0006"
    con = raw(settings)
    try:
        assert con.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0] == 1
    finally:
        con.close()
