"""Compile an account's checked text-to-video board to the existing offline Studio operation."""

from typing import Annotated, Literal

from pydantic import Field, StrictInt, ValidationError, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from factory.backend.api.routes import creative
from factory.backend.core.ids import hash_payload, utcnow
from factory.backend.creative import muse, server_video
from factory.backend.creative.models import CreativeVersion
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Job
from factory.backend.review.service import ReviewError
from factory.backend.services import social_daily as daily, studio_graph as graph, studio_muse as studio
from factory.backend.services.social_time import scheduled_utc

KIND = "video_workflow"
LAUNCH = "video_launch"
LANE = ("idea", "generate", "review")
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Key = Annotated[str, Field(pattern=r"^[a-f0-9]{36}$")]
Minute = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}$")]


class Step(graph.Closed):
    id: graph.KEY
    kind: Literal["idea", "generate", "review"]
    position: graph.Point
    note: Annotated[str, Field(max_length=240)]
    setting: Literal[""]


class Board(graph.Closed):
    flow_id: graph.KEY
    revision: Annotated[StrictInt, Field(ge=1, le=2**31 - 1)]
    nodes: Annotated[list[Step], Field(min_length=3, max_length=3)]
    edges: Annotated[list[graph.Edge], Field(min_length=2, max_length=2)]
    group: Annotated[list[graph.KEY], Field(max_length=3)]

    @model_validator(mode="after")
    def check(self):
        by_kind = {n.kind: n for n in self.nodes}
        if len(by_kind) != 3 or len({n.id for n in self.nodes}) != 3:
            raise ValueError("VIDEO_GRAPH_NODES")
        order = [by_kind[k].id for k in LANE]
        if {(e.source, e.target) for e in self.edges} != set(zip(order, order[1:])):
            raise ValueError("VIDEO_GRAPH_LINKS")
        if self.group and not any(self.group == order[i:i+len(self.group)] for i in range(3)):
            raise ValueError("VIDEO_GRAPH_GROUP")
        if not by_kind["idea"].note.strip() or any(n.note for n in self.nodes if n.kind != "idea"):
            raise ValueError("VIDEO_GRAPH_PROMPT")
        return self


class Save(graph.Closed):
    graph: Board
    connection_id: Literal["muse"] | Key
    capability_sha256: Digest


class Run(graph.Closed):
    sha256: Digest
    confirmed: bool
    max_cost_micros: StrictInt
    local_at: Minute | None = None
    timezone: Annotated[str, Field(min_length=1, max_length=128)] | None = None


def _connection(account, server=None, *, prior_mock=False):
    item = dict(id=server.document_id if server else "muse", mode="MOCK",
                provider=server_video.PROVIDER if server else muse.PROVIDER,
                model=server.payload["model"] if server else (muse.MOCK_MODEL_V1 if prior_mock else muse.MODEL),
                origin=server.payload["origin"] if server else None)
    offer = dict(schema="studio.video-model/1", account_id=account, connection=item,
                 duration=15, ratio="9:16", resolution="720p", external_cost_micros=0,
                 external_calls=False, stage=studio.STAGE)
    return dict(item, capability_sha256=hash_payload(offer))


def _connections(conn, account):
    if studio._connected(conn, account):
        yield _connection(account)
    for row in conn.execute(studio._servers(account).order_by(CreativeVersion.document_id)):
        try:
            yield _connection(account, studio._verified_server(row, account))
        except ReviewError as exc:
            if exc.code != "SERVER_PROFILE_CHANGED":
                raise


def _compile(conn, account, body, *, prior_mock=False):
    server = None if body.connection_id == "muse" else studio._server(conn, account, body.connection_id)
    connection = _connection(account, server, prior_mock=prior_mock)
    if body.capability_sha256 != connection["capability_sha256"]:
        daily.fail("VIDEO_CONNECTION_CHANGED")
    prompt = next(n.note for n in body.graph.nodes if n.kind == "idea")
    spec = studio._spec(conn, account, prompt, "normal", server.document_id if server else None,
                        prior_mock=prior_mock)
    doc = studio._key(account, spec)[:36]
    key = hash_payload([KIND, account, body.graph.flow_id, body.graph.revision, connection["id"]])[:36]
    payload = dict(schema="studio.video-workflow/1", account_id=account, graph=body.graph.model_dump(),
                   connection=connection, doc=doc, doc_sha256=hash_payload(spec))
    return key, payload, spec


def _row(conn, account, kind, key):
    cv = CreativeVersion
    return conn.execute(select(cv.payload, cv.digest).where(cv.account_id == account, cv.kind == kind,
                        cv.document_id == key, cv.version == 1)).one_or_none()


def _load(conn, account, key, *, history=False):
    row = _row(conn, account, KIND, key)
    if not row:
        daily.fail("VIDEO_WORKFLOW_MISSING", 404)
    try:
        data = row.payload
        body = Save(graph=data["graph"], connection_id=data["connection"]["id"],
                    capability_sha256=data["connection"]["capability_sha256"])
        prior = (history and body.connection_id == "muse" and muse.MODEL != muse.MOCK_MODEL_V1
                 and data["connection"]["model"] == muse.MOCK_MODEL_V1)
        expected, canonical, spec = _compile(conn, account, body, prior_mock=prior)
        plan = studio._plan(conn, account, data["doc"], history=prior)
        if (key != expected or data != canonical or hash_payload(canonical) != row.digest
                or spec != plan.payload or plan.digest != data["doc_sha256"]):
            daily.fail("VIDEO_WORKFLOW_CHANGED")
    except (ValidationError, TypeError, KeyError, AttributeError):
        daily.fail("VIDEO_WORKFLOW_CHANGED")
    return row, plan


def _summary(key, data, digest, prompt):
    return dict(id=key, sha256=digest, flow_id=data["graph"]["flow_id"], revision=data["graph"]["revision"],
                connection_id=data["connection"]["id"], prompt=prompt, doc=data["doc"])


def catalog(engine, slug):
    with engine.connect() as conn:
        account = daily._account(conn, slug)
        cv = CreativeVersion
        saved = []
        rows = conn.execute(select(cv.document_id, cv.payload, cv.digest).where(
            cv.account_id == account, cv.kind == KIND, cv.version == 1).order_by(cv.document_id))
        for key, data, digest in rows:
            try:
                if hash_payload(data) == digest and data["account_id"] == account:
                    idea = next(n for n in data["graph"]["nodes"] if n["kind"] == "idea")
                    saved.append(_summary(key, data, digest, " ".join(idea["note"].split())))
            except (StopIteration, KeyError, TypeError, AttributeError):
                continue
        return dict(schema="studio.video-catalog/1", account_id=account, timezone=daily._timezone(conn, slug),
                    connections=list(_connections(conn, account)), workflows=saved)


def launch_digest(conn, account, doc):
    row = _row(conn, account, LAUNCH, doc)
    if row and row.digest != hash_payload(row.payload):
        daily.fail("VIDEO_LAUNCH_CHANGED")
    return row.digest if row else None


def _receipt(conn, account, job):
    """The immutable launch holds the original intent even after a retry moves next_attempt_at."""
    row = _row(conn, account, LAUNCH, job.payload["doc"])
    if not row:
        return None  # The same operation may have been started from the original Studio form.
    data = row.payload
    if (not isinstance(data, dict) or hash_payload(data) != row.digest
            or row.digest != job.payload.get("video_launch_sha256") or data.get("operation_key") != job.idempotency_key
            or data.get("account_id") != account or data.get("doc") != job.payload["doc"]
            or data.get("doc_sha256") != job.payload["digest"]):
        daily.fail("VIDEO_LAUNCH_CHANGED")
    return data


def check_dispatch(conn, job):
    # The worker may resume an acknowledged operation without submitting it again.
    receipt = _receipt(conn, job.account_id, job)
    if not receipt:
        return
    row, plan = _load(conn, job.account_id, receipt["workflow_id"])
    if (row.digest != receipt["sha256"] or plan.document_id != receipt["doc"]
            or job.stage != studio.STAGE or receipt["max_cost_micros"] != 0):
        daily.fail("VIDEO_LAUNCH_CHANGED")
    if receipt["local_at"]:
        zone = daily._timezone(conn, job.payload["slug"])
        if zone != receipt["timezone"]:
            daily.fail("VIDEO_TIMEZONE_CHANGED")
        due = scheduled_utc(receipt["local_at"], zone)
        if due.isoformat() != receipt["scheduled_at"] or utcnow() < due:
            daily.fail("VIDEO_SCHEDULE_CHANGED")


def _detail(conn, account, slug, key, row, plan):
    job = conn.execute(select(studio.jobs).where(Job.account_id == account, Job.stage == studio.STAGE,
                       Job.idempotency_key == studio._key(account, plan.payload))).one_or_none()
    if job and job.payload != studio._payload(account, slug, plan, conn=conn):
        daily.fail("VIDEO_LAUNCH_CHANGED")
    receipt = (_receipt(conn, account, job) if job else None) or {}
    return dict(_summary(key, row.payload, row.digest, plan.payload["input"]["prompt"]),
                account_id=account, timezone=receipt.get("timezone") or daily._timezone(conn, slug),
                graph=row.payload["graph"], connection=row.payload["connection"],
                job_id=job.id if job else None, scheduled_at=receipt.get("scheduled_at"),
                local_at=receipt.get("local_at"))


def read(engine, slug, key):
    with engine.connect() as conn:
        account = daily._account(conn, slug)
        row, plan = _load(conn, account, key, history=True)
        result = _detail(conn, account, slug, key, row, plan)
        if not result["job_id"] and studio._prior_mock(plan.payload):
            daily.fail("VIDEO_CONNECTION_CHANGED")
        return result


class ExistingRehearsal(Exception):
    """The original test already owns this input, even when it has no job yet."""

    def __init__(self, account, plan, body):
        super().__init__("VIDEO_EXISTING_REHEARSAL")
        self.detail = dict(code="VIDEO_EXISTING_REHEARSAL", account_id=account,
                           doc=plan.document_id, doc_sha256=plan.digest,
                           capability_sha256=body.capability_sha256,
                           flow_id=body.graph.flow_id, revision=body.graph.revision)


def save(engine, slug, body):
    with write_transaction(engine) as conn:
        account = daily._account(conn, slug)
        key, payload, spec = _compile(conn, account, body)
        doc = payload["doc"]
        prior = _row(conn, account, studio.KIND, doc)
        if prior and prior.digest != payload["doc_sha256"]:
            # The scenario is intentionally absent from the operation key. Never
            # replace an older simulation or infer a link from that key alone.
            plan = studio._plan(conn, account, doc)
            scenario = plan.payload["scenario"]
            if scenario in ("restart", "lost") and plan.payload == dict(spec, scenario=scenario):
                raise ExistingRehearsal(account, plan, body)
        with Session(conn) as session:
            creative.append(session, account, studio.KIND, payload["doc"], 0, spec)
            creative.append(session, account, KIND, key, 0, payload)
        return _detail(conn, account, slug, key, *_load(conn, account, key))


def run(engine, settings, slug, key, body):
    if (not body.confirmed or body.max_cost_micros != 0
            or (body.local_at is None) != (body.timezone is None)):
        daily.fail("VIDEO_CONFIRMATION_REQUIRED", 422)
    studio._tools(settings)
    with write_transaction(engine) as conn:
        account = daily._account(conn, slug)
        row, plan = _load(conn, account, key)
        if row.digest != body.sha256:
            daily.fail("VIDEO_WORKFLOW_CHANGED")
        current = _detail(conn, account, slug, key, row, plan)
        if current["job_id"]:
            if (body.local_at != current["local_at"]
                    or (body.local_at and body.timezone != current["timezone"])):
                daily.fail("VIDEO_INTENT_CONFLICT")
            return current
        due = None
        if body.local_at:
            if body.timezone != current["timezone"]:
                daily.fail("VIDEO_TIMEZONE_CHANGED")
            due = scheduled_utc(body.local_at, body.timezone)
            if due <= utcnow():
                daily.fail("VIDEO_TIME_PAST", 422)
        receipt = dict(account_id=account, operation_key=studio._key(account, plan.payload),
                       workflow_id=key, sha256=row.digest,
                       doc=plan.document_id, doc_sha256=plan.digest, max_cost_micros=0, timezone=body.timezone,
                       local_at=body.local_at, scheduled_at=due.isoformat() if due else None)
        with Session(conn) as session:
            creative.append(session, account, LAUNCH, plan.document_id, 0, receipt)
        job = studio.enqueue_mock(conn, account, slug, plan, due=due)
        if not job.created:
            daily.fail("VIDEO_INTENT_CONFLICT")
        return _detail(conn, account, slug, key, row, plan)
