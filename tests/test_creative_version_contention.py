import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

from sqlalchemy import event, func, select

from factory.backend.creative.models import CreativeVersion
from factory.backend.database.base import write_transaction
from test_creative_library import ROOT, UI, studio  # noqa: F401 - seeded, isolated API fixture


def test_character_save_waits_for_a_writer_and_keeps_version_semantics(studio):
    api, writer_engine = studio
    key = str(uuid4())
    url = f"{ROOT}/characters/{key}?expected=0"
    body = {"name": "First actor", "person": "fictional", "traits": {}}
    request_engine = api.app.state.engine
    reached_writer = Event()

    def before_execute(conn, cursor, statement, parameters, context, executemany):
        if statement == "BEGIN IMMEDIATE":
            reached_writer.set()

    def handle_error(context):
        # A deferred transaction that already read the account cannot wait
        # while upgrading its snapshot. Release the holder and surface its error.
        code = getattr(context.original_exception, "sqlite_errorcode", None)
        if code is not None and (code & 0xFF) == sqlite3.SQLITE_BUSY:
            reached_writer.set()

    event.listen(request_engine, "before_cursor_execute", before_execute)
    event.listen(request_engine, "handle_error", handle_error)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            with write_transaction(writer_engine):
                first = pool.submit(api.put, url, headers=UI, json=body)
                assert reached_writer.wait(10), "save did not reach SQLite's writer boundary"
            response = first.result(timeout=10)
    finally:
        event.remove(request_engine, "before_cursor_execute", before_execute)
        event.remove(request_engine, "handle_error", handle_error)

    assert response.status_code == 200, response.text
    assert response.json()["version"] == 1
    assert api.put(url, headers=UI, json=body).json() == response.json()
    conflict = api.put(url, headers=UI, json={**body, "name": "Different actor"})
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "STALE_VERSION"
    with writer_engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(CreativeVersion).where(
            CreativeVersion.document_id == key)) == 1
