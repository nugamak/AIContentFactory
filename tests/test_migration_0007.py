"""Migration 0007 (S2.1, DECISIONS S2-EDITDOC-05, 22): the structural same-item / same-account integrity is tested with
real DML on the migrated SQLite database, never assumed from the generated DDL; the upgrade keeps the S1 rows, a
round trip without S2 rows is clean, and a downgrade with S2 rows is refused."""

from __future__ import annotations

import sqlite3

import pytest
from alembic import command
from review_helpers import completed_run, other_account
from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError
from test_pipeline_prepare import env as _prepare_env
from test_pipeline_rank import items_of

from factory.backend.core.ids import new_ulid, utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.migrate import alembic_config, current_revision, head_revision, upgrade
from factory.backend.database.models import Artifact, ContentItem, EditDocumentVersion, ReviewDecision
from factory.backend.review import editdoc

prepare_env = _prepare_env


@pytest.fixture
def db(prepare_env):
    settings, engine, account_id = prepare_env
    run_id, items = completed_run(prepare_env)
    return settings, engine, account_id, run_id, items


def version_row(item, *, version_no=1, account_id=None, based_on=None, kind="CLIP_EDIT", transcript="item"):
    payload = editdoc.build(source={"artifact_id": "S" * 26, "sha256": "a" * 64},
                            transcript={"artifact_id": "T" * 26, "sha256": "b" * 64}, first_word=0, last_word=3,
                            start_us=0, end_us=2_000_000, algo=editdoc.SEED_ALGO, framing_policy="FIT_BLUR")
    return {"id": new_ulid(), "account_id": account_id or item["account_id"], "content_item_id": item["id"],
            "version_no": version_no, "kind": kind, "schema": 1, "payload": payload,
            "payload_sha256": editdoc.payload_sha256(payload), "source_artifact_id": item["transcript_artifact_id"],
            "transcript_artifact_id": item["transcript_artifact_id"] if transcript == "item" else transcript,
            "based_on_version_id": based_on, "client_request_id": None, "request_sha256": None, "created_by": "test",
            "created_at": utcnow()}


def decision_row(item, version_id, *, decision="REJECTED", reason="WEAK_HOOK", note=None, subject=None, sha=None,
                 account_id=None):
    return {"id": new_ulid(), "account_id": account_id or item["account_id"], "content_item_id": item["id"],
            "edit_version_id": version_id, "edit_payload_sha256": "c" * 64, "decision": decision, "reason_code": reason,
            "note": note, "subject_artifact_id": subject, "subject_artifact_sha256": sha, "decided_by": "test",
            "decided_at": utcnow()}


def insert_row(engine, table, row):
    with write_transaction(engine) as conn:
        conn.execute(insert(table).values(**row))


def refused(engine, table, row):
    with pytest.raises(IntegrityError):
        insert_row(engine, table, row)


def set_item(engine, item_id, **values):
    with write_transaction(engine) as conn:
        conn.execute(update(ContentItem.__table__).where(ContentItem.id == item_id).values(**values))


EDV, RD = EditDocumentVersion.__table__, ReviewDecision.__table__


def test_the_head_includes_0007_and_the_foreign_key_check_is_clean(db):
    settings, engine, *_ = db
    assert current_revision(settings.db_url) == head_revision(settings.db_url) == "0010"   # latest head includes local publication preparation
    with engine.connect() as c:
        assert c.exec_driver_sql("PRAGMA foreign_key_check").all() == []


def test_existing_items_have_null_pointers_and_stay_new(db):
    _settings, engine, _a, run_id, _items = db
    rows = items_of(engine, run_id)
    assert rows and all((r["current_edit_version_id"], r["current_review_decision_id"], r["review_state"]) ==
                        (None, None, "NEW") for r in rows)


def test_a_version_belongs_to_its_items_account_and_its_base_to_the_same_item(db):
    _settings, engine, account_id, _run, items = db
    first, second = items[0], items[1]
    stranger = other_account(engine, account_id)
    refused(engine, EDV, version_row(first, account_id=stranger))                           # item / account mismatch
    seed = version_row(first)
    insert_row(engine, EDV, seed)
    other_seed = version_row(second)
    insert_row(engine, EDV, other_seed)
    refused(engine, EDV, version_row(first, version_no=2, based_on=other_seed["id"]))      # base of another item
    insert_row(engine, EDV, version_row(first, version_no=2, based_on=seed["id"]))
    refused(engine, EDV, version_row(first, version_no=2, based_on=seed["id"]))            # version_no is unique
    refused(engine, EDV, version_row(first, version_no=0))
    refused(engine, EDV, version_row(first, version_no=3, kind="GENERATED"))
    refused(engine, EDV, version_row(first, version_no=3, transcript=None))                 # CLIP_EDIT needs one
    bad = version_row(first, version_no=3)
    bad.update(client_request_id="k-00000001", request_sha256=None)
    refused(engine, EDV, bad)


def test_the_current_pointers_must_name_rows_of_the_same_item(db):
    _settings, engine, _a, _run, items = db
    first, second = items[0], items[1]
    mine, theirs = version_row(first), version_row(second)
    insert_row(engine, EDV, mine)
    insert_row(engine, EDV, theirs)
    with pytest.raises(IntegrityError):
        set_item(engine, first["id"], current_edit_version_id=theirs["id"])
    set_item(engine, first["id"], current_edit_version_id=mine["id"])
    their_decision = decision_row(second, theirs["id"])
    insert_row(engine, RD, their_decision)
    with pytest.raises(IntegrityError):
        set_item(engine, first["id"], review_state="REJECTED", current_review_decision_id=their_decision["id"])
    my_decision = decision_row(first, mine["id"])
    insert_row(engine, RD, my_decision)
    set_item(engine, first["id"], review_state="REJECTED", current_review_decision_id=my_decision["id"])
    set_item(engine, first["id"], review_state="NEW", current_review_decision_id=None, current_edit_version_id=None)


def test_the_projection_and_state_checks(db):
    _settings, engine, _a, _run, items = db
    row = items[0]
    version = version_row(row)
    insert_row(engine, EDV, version)
    decision = decision_row(row, version["id"])
    insert_row(engine, RD, decision)
    for values in ({"review_state": "REJECTED"}, {"review_state": "NEW", "current_review_decision_id": decision["id"]},
                   {"review_state": "MAYBE"}):
        with pytest.raises(IntegrityError):
            set_item(engine, row["id"], **values)


def test_a_decision_needs_its_items_version_account_and_subject(db):
    _settings, engine, account_id, _run, items = db
    first, second = items[0], items[1]
    mine, theirs = version_row(first), version_row(second)
    insert_row(engine, EDV, mine)
    insert_row(engine, EDV, theirs)
    refused(engine, RD, decision_row(first, theirs["id"]))                                  # another item's version
    refused(engine, RD, decision_row(first, mine["id"], account_id=other_account(engine, account_id)))
    refused(engine, RD, decision_row(first, mine["id"], subject=second["suggestion_preview_artifact_id"], sha="d" * 64))
    insert_row(engine, RD, decision_row(first, mine["id"], subject=first["suggestion_preview_artifact_id"], sha="d" * 64))
    refused(engine, RD, decision_row(first, mine["id"], subject=first["suggestion_preview_artifact_id"], sha=None))
    refused(engine, RD, decision_row(first, mine["id"], reason=None))                        # REJECTED needs a reason
    refused(engine, RD, decision_row(first, mine["id"], decision="CLEARED", reason="WEAK_HOOK"))
    refused(engine, RD, decision_row(first, mine["id"], reason="BORING"))
    refused(engine, RD, decision_row(first, mine["id"], reason="OTHER", note=" \t\n"))
    insert_row(engine, RD, decision_row(first, mine["id"], reason="OTHER", note="the audio pops"))
    insert_row(engine, RD, decision_row(first, mine["id"], decision="CLEARED", reason=None))
    refused(engine, RD, decision_row(first, mine["id"], decision="APPROVED", reason=None))  # needs a subject
    refused(engine, RD, decision_row(first, mine["id"], decision="UNDONE", reason=None))


def test_the_schema_is_ready_for_s2_2_approvals(db):
    """S2.2 needs no review_decisions rebuild: an APPROVED row with a subject is accepted and may be the current decision
    (the S2.1 service and API still refuse APPROVED)."""
    _settings, engine, _a, _run, items = db
    row = items[0]
    version = version_row(row)
    insert_row(engine, EDV, version)
    approved = decision_row(row, version["id"], decision="APPROVED", reason=None,
                            subject=row["suggestion_preview_artifact_id"], sha="e" * 64)
    insert_row(engine, RD, approved)
    set_item(engine, row["id"], current_edit_version_id=version["id"], review_state="APPROVED",
             current_review_decision_id=approved["id"])
    with engine.connect() as c:
        assert c.execute(select(ContentItem.review_state).where(ContentItem.id == row["id"])).scalar() == "APPROVED"


def test_history_rows_cannot_be_deleted_while_referenced(db):
    _settings, engine, _a, _run, items = db
    row = items[0]
    version = version_row(row)
    insert_row(engine, EDV, version)
    insert_row(engine, RD, decision_row(row, version["id"]))
    with pytest.raises(IntegrityError):
        with write_transaction(engine) as conn:
            conn.execute(EDV.delete().where(EDV.c.id == version["id"]))                     # RESTRICT


def test_the_artifact_parent_key_exists(db):
    settings, *_ = db
    con = sqlite3.connect(settings.db_path)
    try:
        sql = con.execute("SELECT sql FROM sqlite_master WHERE name = 'uq_artifacts_id_content_item'").fetchone()[0]
    finally:
        con.close()
    assert sql == "CREATE UNIQUE INDEX uq_artifacts_id_content_item ON artifacts (id, content_item_id)"


def test_a_round_trip_without_s2_rows_keeps_the_s1_rows(db):
    settings, engine, _a, run_id, _items = db
    before = [{k: v for k, v in r.items() if k not in ("current_edit_version_id", "current_review_decision_id")}
              for r in items_of(engine, run_id)]
    with engine.connect() as c:
        artifacts_before = c.execute(select(Artifact.id).order_by(Artifact.id)).scalars().all()
    engine.dispose()
    command.downgrade(alembic_config(settings.db_url), "0006")
    con = sqlite3.connect(settings.db_path)
    try:
        assert {r[0] for r in con.execute("SELECT name FROM sqlite_master")} & {
            "edit_document_versions", "review_decisions", "uq_artifacts_id_content_item"} == set()
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        con.close()
    upgrade(settings.db_url)
    assert current_revision(settings.db_url) == head_revision(settings.db_url)               # 0007, then 0008
    after = [{k: v for k, v in r.items() if k not in ("current_edit_version_id", "current_review_decision_id")}
             for r in items_of(engine, run_id)]
    assert after == before
    with engine.connect() as c:
        assert c.execute(select(Artifact.id).order_by(Artifact.id)).scalars().all() == artifacts_before
        assert c.exec_driver_sql("PRAGMA foreign_key_check").all() == []


def test_a_downgrade_is_refused_while_s2_rows_exist(db):
    settings, engine, _a, _run, items = db
    insert_row(engine, EDV, version_row(items[0]))
    engine.dispose()
    with pytest.raises(RuntimeError, match="S2 edit versions or review decisions exist"):
        command.downgrade(alembic_config(settings.db_url), "0006")
    assert current_revision(settings.db_url) == "0007"
