"""One executable Studio lane. No client-supplied callables, paths, or routing policy."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError, model_validator
from sqlalchemy import select

from factory.backend.core.ids import hash_payload
from factory.backend.database.models import Job
from factory.backend.jobs.queue import JobSpec, enqueue_in
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import social_daily as daily

STAGE = "creative.daily.export_review"
KEY = Annotated[str, Field(pattern=r"^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$")]
Coordinate = Annotated[float, Field(ge=-100000, le=100000, allow_inf_nan=False)]


class Closed(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Point(Closed):
    x: Coordinate
    y: Coordinate


class Node(Closed):
    id: KEY
    kind: Literal["assembly", "finalize", "review"]
    position: Point
    note: Literal[""]
    setting: Literal["", "0", "1"]


class Edge(Closed):
    source: KEY
    target: KEY


class Graph(Closed):
    flow_id: KEY
    revision: Annotated[StrictInt, Field(ge=1, le=2147483647)]
    nodes: Annotated[list[Node], Field(min_length=3, max_length=3)]
    edges: Annotated[list[Edge], Field(min_length=2, max_length=2)]
    group: Annotated[list[KEY], Field(max_length=3)]

    @model_validator(mode="after")
    def lane(self):
        by_kind = {n.kind: n for n in self.nodes}
        if len(by_kind) != 3 or len({n.id for n in self.nodes}) != 3:
            raise ValueError("CUT_GRAPH_NODES")
        order = [by_kind[k].id for k in ("assembly", "finalize", "review")]
        if {(e.source, e.target) for e in self.edges} != set(zip(order, order[1:])):
            raise ValueError("CUT_GRAPH_LINKS")
        if self.group and not any(self.group == order[i:i + len(self.group)] for i in range(3)):
            raise ValueError("CUT_GRAPH_GROUP")
        if any(n.setting for n in self.nodes if n.kind != "finalize"):
            raise ValueError("CUT_GRAPH_SETTING")
        return self


class ReviewGrant(Closed):
    rights_confirmed: bool
    audio_intent: Literal["AUDIBLE", "INTENTIONAL_SILENCE"]


def compile_graph(data, tool):
    try:
        g = Graph.model_validate(data)
    except ValidationError:
        daily.fail("CUT_GRAPH_INVALID", 422)
    node = next(n for n in g.nodes if n.kind == "finalize")
    if tool["tool_id"] != "daily.finalize" or tool["audio_kbps"] != (128 if node.setting == "1" else 96):
        daily.fail("CUT_GRAPH_SETTING_CHANGED", 422)
    return g.model_dump()


def consent(graph, grant):
    if not graph and grant is None:
        return
    if not graph or not isinstance(grant, dict) or grant.get("rights_confirmed") is not True:
        daily.fail("CUT_GRAPH_RIGHTS_REQUIRED", 422)
    if grant.get("audio_intent") != graph["audio_intent"]:
        daily.fail("CUT_GRAPH_AUDIO_CHANGED", 422)


def _spec(account, slug, entry, pin, job_id, graph):
    payload = {"account": account, "slug": slug, "entry_id": entry, "assembly_job": job_id,
               "workflow": pin, "audio_intent": graph["audio_intent"], "rights_confirmed": True}
    return JobSpec(STAGE, ResourceClass.CPU, payload, account_id=account,
                   idempotency_key=hash_payload([STAGE, account, entry, pin["version"], pin["sha256"]]))


def _find(conn, spec):
    row = conn.execute(select(Job.id, Job.payload, Job.state, Job.attempts, Job.result).where(
        Job.stage == STAGE, Job.account_id == spec.account_id, Job.idempotency_key == spec.key())).one_or_none()
    if not row or row.payload != spec.payload:
        daily.fail("CUT_GRAPH_JOB_CHANGED")
    return row


def enqueue(conn, account, slug, entry, pin, export, graph):
    spec = _spec(account, slug, entry, pin, export["job_id"], graph)
    enqueue_in(conn, spec)
    return {**export, "review_job_id": _find(conn, spec).id}


def progress(conn, trace, pin, graph):
    spec = _spec(trace["account_id"], trace["account_slug"], trace["workflow_id"], pin, trace["run_id"], graph)
    row = _find(conn, spec)
    state = row.result or {}
    if state.get("review") and state["review"] != trace["review"]:
        daily.fail("CUT_GRAPH_REVIEW_CHANGED")
    return {"job_id": row.id, "state": row.state, "attempts": row.attempts,
            "phase": state.get("phase", "ASSEMBLY"), "master": state.get("master")}


def check_job(conn, ctx):
    """Fence both the assembly and its continuation before each durable write."""
    from factory.backend.services import daily_assembly as assembly, edit_workflow

    p = ctx.payload
    account, slug, entry = p["account"], p["slug"], p["entry_id"]
    row = conn.execute(assembly._jobs(account, entry).where(Job.id == p["assembly_job"])).one_or_none()
    if not row or row.payload.get("workflow") != p["workflow"] or row.payload["account_id"] != account:
        daily.fail("CUT_GRAPH_JOB_CHANGED")
    edit_workflow.check_binding(conn, row.payload)
    version = edit_workflow._revision(conn, account, entry, p["workflow"])
    graph = version.payload.get("graph")
    if not graph or _find(conn, _spec(account, slug, entry, p["workflow"], row.id, graph)).id != ctx.lease.job_id:
        daily.fail("CUT_GRAPH_JOB_CHANGED")
    if p["rights_confirmed"] is not True or p["audio_intent"] != graph["audio_intent"]:
        daily.fail("CUT_GRAPH_RIGHTS_REQUIRED")
