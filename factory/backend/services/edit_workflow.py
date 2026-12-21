"""One immutable Daily recipe. Execution always belongs to the existing assembly worker."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from factory.backend.api.routes import creative
from factory.backend.core.ids import hash_payload
from factory.backend.creative.models import CreativeVersion
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Job
from factory.backend.jobs.control import kill_switch_engaged
from factory.backend.jobs.states import JobState
from factory.backend.services import connection_tools, daily_template, social_daily as daily, studio_graph

KIND = "daily_export"


def _rows(account, entry_id):
    return select(CreativeVersion.version, CreativeVersion.digest, CreativeVersion.payload).where(
        CreativeVersion.account_id == account, CreativeVersion.document_id == entry_id,
        CreativeVersion.kind == KIND).order_by(CreativeVersion.version.desc())


def _pin(row):
    if hash_payload(row.payload) != row.digest:
        daily.fail("CUT_WORKFLOW_CORRUPT")
    return {"version": row.version, "sha256": row.digest, **row.payload["input"], **row.payload["tool"]}


def _revision(conn, account, entry_id, pin):
    row = conn.execute(_rows(account, entry_id).where(CreativeVersion.version == pin["version"])).first()
    if not row or row.digest != pin["sha256"]:
        daily.fail("CUT_WORKFLOW_STALE")
    return row


def _present(row):
    pin = _pin(row)
    if "graph" in row.payload:
        pin["graph"] = row.payload["graph"]
    return pin


def history(engine, slug, entry_id, *, sources=False):
    from factory.backend.services import daily_assembly as assembly

    with engine.connect() as conn:
        account = daily._account(conn, slug)
        daily._entry(conn, account, entry_id)
        result = {"versions": [_present(row) for row in conn.execute(_rows(account, entry_id))]}
        if sources:
            # Hints only. The save and run paths re-read the exact receipt, bytes and grants.
            query = assembly._jobs(account, entry_id).where(
                Job.state == JobState.COMPLETED, Job.payload["workflow"].as_string().is_(None))
            result["sources"] = [
                {"job_id": row.id, "sha256": row.result["sha256"], "audio": row.result["audio"]}
                for row in conn.execute(query.order_by(Job.created_at.desc(), Job.id.desc()).limit(30))
                if row.result and row.result.get("sha256") and row.result.get("audio")
                and "workflow" not in row.payload and row.payload.get("account_id") == account
                and row.result.get("entry_id") == entry_id and row.result.get("account_slug") == slug]
        return result


def _document(source, tool, payload, graph=None):
    document = {"schema": "daily-export/1", "account_id": payload["account_id"], "entry_id": payload["entry_id"],
            "packet_sha256": payload["packet_sha256"], "edit_sha256": hash_payload(payload),
            "steps": ["saved_assembly", "daily.finalize", "review_handoff"], "tool": tool,
            "input": source, "max_external_cost_usd_micros": 0}
    if graph is not None:
        document["schema"] = "daily-export/2"
        document["graph"] = {
            "data": studio_graph.compile_graph(graph, tool),
            "audio_intent": "AUDIBLE" if payload.get("lines") or payload.get("narration") else "INTENTIONAL_SILENCE"}
    return document


def _source(conn, account, packet, selection):
    from factory.backend.services import daily_assembly as assembly

    row = assembly._completed(conn, account, packet, selection["source_job_id"])
    if "workflow" in row.payload or row.result["sha256"] != selection["source_sha256"]:
        daily.fail("CUT_WORKFLOW_SOURCE_CHANGED")
    if row.payload["account_id"] != account or row.payload["account_slug"] != packet["account_slug"]:
        daily.fail("CUT_WORKFLOW_SOURCE_CHANGED")
    assembly.output(conn, account, row.result)
    return {k: v for k, v in row.payload.items() if k != "previous_job_id"}


def _guard(conn, slug, body):
    account = daily._account(conn, slug)
    if kill_switch_engaged(conn):
        daily.fail("SOCIAL_FACTORY_STOPPED")
    if body["confirmed"] is not True:
        daily.fail("CUT_RIGHTS_CONFIRMATION_REQUIRED", 422)
    if type(body["max_external_cost_usd_micros"]) is not int or body["max_external_cost_usd_micros"] != 0:
        daily.fail("CUT_TOOL_BUDGET", 422)
    return account


def _check_template(conn, settings, account, packet):
    entry = daily._entry(conn, account, packet["entry_id"])
    if daily_template.is_template(entry):
        quote = daily_template.edit_quote(conn, settings, entry, packet)
        if quote["blocker"]:
            daily.fail(quote["blocker"])


def save(engine, settings, slug, entry_id, body):
    with engine.connect() as conn:
        account = _guard(conn, slug, body)
    tool = connection_tools.resolve(settings, slug, account, body)
    with write_transaction(engine) as conn:
        if _guard(conn, slug, body) != account:
            daily.fail("CUT_WORKFLOW_STALE")
        packet = daily.production_packet(engine, slug, entry_id, connection=conn)
        _check_template(conn, settings, account, packet)
        source = {key: body[key] for key in connection_tools.INPUT["required"]}
        spec = _document(source, tool, _source(conn, account, packet, source), body.get("graph"))
        last = conn.execute(_rows(account, entry_id).limit(1)).first()
        if last and last.payload == spec and body["expected_version"] in (last.version, last.version - 1):
            return _present(last)
        if body["expected_version"] != (last.version if last else 0):
            daily.fail("CUT_WORKFLOW_STALE")
        with Session(conn) as session:
            creative.append(session, account, KIND, entry_id, body["expected_version"], spec)
        return _present(conn.execute(_rows(account, entry_id).limit(1)).one())


def check_binding(conn, payload):
    pin = payload["workflow"]
    row = _revision(conn, payload["account_id"], payload["entry_id"], pin)
    unwrapped = {k: v for k, v in payload.items() if k != "workflow"}
    graph = row.payload.get("graph")
    expected = _document(row.payload["input"], row.payload["tool"], unwrapped, graph["data"] if graph else None)
    if (pin != _pin(row) or row.payload != expected
            or daily._account(conn, payload["account_slug"]) != payload["account_id"]):
        daily.fail("CUT_WORKFLOW_CHANGED")


def run(engine, settings, slug, entry_id, body):
    from factory.backend.services import daily_assembly as assembly

    with engine.connect() as conn:
        account = _guard(conn, slug, body)
        daily._entry(conn, account, entry_id)
        pin = _pin(_revision(conn, account, entry_id, body))
    tool = connection_tools.resolve(settings, slug, account, pin)
    with write_transaction(engine) as conn:
        if _guard(conn, slug, body) != account:
            daily.fail("CUT_WORKFLOW_STALE")
        packet = daily.production_packet(engine, slug, entry_id, connection=conn)
        _check_template(conn, settings, account, packet)
        payload = _source(conn, account, packet, pin)
        payload["workflow"] = pin
        saved = _revision(conn, account, entry_id, pin).payload
        if saved["tool"] != tool:
            daily.fail("CUT_TOOL_CHANGED")
        graph = saved.get("graph")
        studio_graph.consent(graph, body.get("review"))
        assembly._validate(conn, packet, payload)
        export = assembly.enqueue_validated(conn, account, packet, payload)
        if graph:
            return studio_graph.enqueue(conn, account, slug, entry_id, pin, export, graph)
        return export


def trace(engine, slug, entry_id, version, digest):
    """Read one immutable execution without re-submission, even if the encoder is now offline."""
    from factory.backend.services import daily_assembly as assembly, whole_review

    with engine.connect() as conn:
        account = daily._account(conn, slug)
        entry = daily._entry(conn, account, entry_id)
        revision = _revision(conn, account, entry_id, {"version": version, "sha256": digest})
        pin = _pin(revision)
        # A newer assembly may already own the entry's current Review pointer.
        # Only the job for this pin can identify its historical whole-cut run.
        query = assembly._jobs(account, entry_id).add_columns(Job.attempts).where(
            Job.payload["workflow"]["version"].as_integer() == version)
        rows = conn.execute(query.limit(2)).all()
        if len(rows) > 1:
            daily.fail("CUT_WORKFLOW_CHANGED")
        row = rows[0] if rows else None
        output = {"schema": "factory.run/1", "account_id": account, "account_slug": slug,
                  "workflow_id": entry_id,
                  "version": version, "sha256": digest, "node_id": pin["tool_id"],
                  "connection_id": pin["connection_id"], "source_job_id": pin["source_job_id"],
                  "source_sha256": pin["source_sha256"], "run_id": None, "attempts": 0,
                  "state": "NOT_STARTED", "error_code": None, "output": None, "review": None}
        if row is None:
            return output
        if row.payload.get("account_id") != account or row.payload.get("workflow") != pin:
            daily.fail("CUT_WORKFLOW_CHANGED")
        check_binding(conn, row.payload)
        output.update(run_id=row.id, attempts=row.attempts, state=row.state,
                      error_code=assembly._dto(row)["error_code"])
        if row.state == JobState.COMPLETED:
            packet = daily.production_packet(engine, slug, entry_id, connection=conn)
            receipt = assembly.result(conn, account, packet, row.id)
            output["output"] = {key: receipt[key] for key in connection_tools.OUTPUT["required"]}
            output["review"] = whole_review._replay(conn, account, entry, row.id, checked_receipt=receipt)
        if graph := revision.payload.get("graph"):
            output["graph_run"] = studio_graph.progress(conn, output, pin, graph)
        return output


def preflight(ctx, packet, payload):
    """Repeat live checks after the queue wait, before creating temporary media."""
    from factory.backend.services import daily_assembly as assembly

    pin = payload["workflow"]
    account = payload["account_id"]
    tool = connection_tools.resolve(ctx.settings, payload["account_slug"], account, pin)
    with ctx.engine.connect() as conn:
        daily._fenced(conn, ctx.lease)
        job = conn.execute(assembly._jobs(account, payload["entry_id"]).where(
            Job.id == ctx.lease.job_id)).first()
        if not job or job.payload != payload or any(pin[key] != value for key, value in tool.items()):
            daily.fail("CUT_WORKFLOW_CHANGED")
        _check_template(conn, ctx.settings, account, packet)
        _source(conn, account, packet, pin)
