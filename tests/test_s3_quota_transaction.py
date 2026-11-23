"""Reserve and settle a video-upload ticket with the local intent in one SQLite write transaction."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier

import pytest
from sqlalchemy import select

from factory.backend.database.base import write_transaction
from factory.backend.database.models import AuditLog, QuotaLedgerEntry
from factory.backend.discovery.quota import QuotaGuard, QuotaRefused
from factory.backend.services import audit
from test_discovery import cfg, disc


def observe(engine):
    q = QuotaLedgerEntry.__table__
    with engine.connect() as conn:
        rows = list(conn.execute(select(q.c.id, q.c.outcome, q.c.units, q.c.settled_at)))
        events = list(conn.scalars(select(AuditLog.entity_id).where(AuditLog.action == "fixture.intent")))
    return rows, events


def local_intent(conn, ticket):
    audit.record(conn, actor="ui", action="fixture.intent", entity_type="PUBLICATION", entity_id=ticket.id)


def test_intent_and_reservation_commit_and_rollback_together(disc):
    settings, engine, account, _ = disc
    guard = QuotaGuard(engine, cfg(settings), "FIXTURE", account_id=account.id)
    with pytest.raises(RuntimeError, match="interrupted"):
        with write_transaction(engine) as conn:
            ticket = guard.reserve_in(conn, "videos.insert")
            local_intent(conn, ticket)
            raise RuntimeError("interrupted")
    assert observe(engine) == ([], [])
    with write_transaction(engine) as conn:
        ticket = guard.reserve_in(conn, "videos.insert")
        local_intent(conn, ticket)
    rows, events = observe(engine)
    assert rows == [(ticket.id, "RESERVED", 1, None)] and events == [ticket.id]

    ticket.settle("NOT_SENT")
    with pytest.raises(RuntimeError):
        with write_transaction(engine) as conn:
            guard.settle_in(conn, ticket)
            raise RuntimeError("interrupted before outcome commit")
    assert observe(engine)[0] == rows
    with write_transaction(engine) as conn:
        guard.settle_in(conn, ticket)
    final = observe(engine)[0]
    assert final[0][0:3] == (ticket.id, "NOT_SENT", 0)
    with write_transaction(engine) as conn:
        guard.settle_in(conn, ticket)
    assert observe(engine)[0] == final
    with pytest.raises(ValueError):
        with write_transaction(engine) as conn:
            guard.settle_in(conn, replace(ticket, outcome="OK"))
    assert observe(engine)[0] == final


def test_only_own_account_can_settle_and_original_cost_is_retained(disc):
    settings, engine, gaming, food = disc
    guard = QuotaGuard(engine, cfg(settings), "FIXTURE", account_id=gaming.id)
    with write_transaction(engine) as conn:
        ticket = guard.reserve_in(conn, "videos.insert")
    ticket.settle("ERROR", http_status=503)
    with pytest.raises(ValueError):
        with write_transaction(engine) as conn:
            replace(guard, account_id=food.id).settle_in(conn, ticket)
    altered = guard.cfg.model_copy(update={"operations": {}})
    with write_transaction(engine) as conn:
        replace(guard, cfg=altered).settle_in(conn, ticket)
    row, = observe(engine)[0]
    assert row[0:3] == (ticket.id, "ERROR", 1) and row[3] is not None


def test_transactional_quota_refuses_non_writer_connection(disc):
    settings, engine, account, _ = disc
    guard = QuotaGuard(engine, cfg(settings), "FIXTURE", account_id=account.id)
    with engine.connect() as conn:
        with pytest.raises(ValueError):
            guard.reserve_in(conn, "videos.insert")
    with engine.begin() as conn:
        with pytest.raises(ValueError):
            guard.reserve_in(conn, "videos.insert")
    assert observe(engine) == ([], [])


def test_two_publishers_cannot_commit_two_intents_for_one_quota_slot(disc):
    settings, engine, account, _ = disc
    config = cfg(settings)
    buckets = dict(config.buckets)
    buckets["VIDEO_UPLOADS"] = buckets["VIDEO_UPLOADS"].model_copy(update={"factory_allowance_per_day": 1})
    guard = QuotaGuard(engine, config.model_copy(update={"buckets": buckets}), "FIXTURE", account_id=account.id)
    start = Barrier(2)
    def claim():
        start.wait(timeout=5)
        try:
            with write_transaction(engine) as conn:
                ticket = guard.reserve_in(conn, "videos.insert")
                local_intent(conn, ticket)
            return ticket.id
        except QuotaRefused as exc:
            assert exc.code == "FACTORY_ALLOWANCE_EXHAUSTED"
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: claim(), range(2)))
    winner, = [value for value in results if value is not None]
    assert observe(engine) == ([(winner, "RESERVED", 1, None)], [winner])
