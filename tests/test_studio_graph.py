"""A saved Studio graph drives actual Daily and Review workers. No approval or publisher."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from factory.backend.api.app import create_app
from factory.backend.core.ids import utcnow
from factory.backend.database.models import Artifact, ContentItem, Job
from factory.backend.jobs.queue import JobQueue, LeaseLost
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import daily_episode, studio_graph
from factory.backend.workers.context import JobContext
from factory.backend.workers.runner import Worker
from tests.loopback_client import TestClient
from test_creative_library import UI, studio
from test_creative_reference_cut import story
from test_edit_workflow import post, run_body, saved
from test_social_daily import ok

GRANT = {"rights_confirmed": True, "audio_intent": "AUDIBLE"}


def lane(setting="0"):
    nodes = [{"id": str(uuid4()), "kind": k, "position": {"x": i * 240, "y": i / 2}, "note": "",
              "setting": setting if k == "finalize" else ""} for i, k in enumerate(["assembly", "finalize", "review"])]
    edges = [dict(source=a["id"], target=b["id"]) for a, b in zip(nodes, nodes[1:])]
    return {"flow_id": str(uuid4()), "revision": 1, "nodes": nodes[::-1], "edges": edges[::-1],
            "group": [n["id"] for n in nodes[:2]]}


def test_only_the_wired_typed_lane_is_compiled():
    graph = lane()
    tool = {"tool_id": "daily.finalize", "audio_kbps": 96}
    assert studio_graph.compile_graph(graph, tool) == graph
    for mutate in [
        lambda g: g["edges"].pop(),
        lambda g: g["edges"][1].update(target=g["nodes"][2]["id"]),
        lambda g: g["edges"][0].update(target=g["nodes"][2]["id"]),
        lambda g: g["nodes"][1].update(id=g["nodes"][0]["id"]),
        lambda g: g["nodes"][1].update(setting="1"),
        lambda g: g["nodes"][0].update(kind="publish"),
        lambda g: g["group"].reverse(),
        lambda g: g["nodes"][1].update(note="not an instruction"),
        lambda g: g["nodes"][1]["position"].update(x=float("nan")),
        lambda g: g.update(url="https://invalid.invalid"),
        lambda g: g.update(revision=True),
    ]:
        invalid = deepcopy(graph)
        mutate(invalid)
        from factory.backend.review.service import ReviewError
        with pytest.raises(ReviewError):
            studio_graph.compile_graph(invalid, tool)


def test_graph_rejects_bad_grants_and_cannot_upgrade_old_pins(story, saved):
    api, db, *_ = story
    _, root, source, offer = saved
    path = root + "/workflow"
    inputs = ok(api.get(path, params={"sources": True}))["sources"]
    assert inputs == [dict(job_id=offer(0)["source_job_id"], sha256=source["sha256"], audio=source["audio"])]
    old = post(api, path, offer(0))
    graph = lane("1")
    body = {**offer(1), "graph": graph}
    for invalid in [dict(connection_id=old["connection_id"], capability_sha256=old["capability_sha256"]),
                    dict(graph=graph | {"edges": []}), dict(graph=graph | {"adapter": "cmd"}),
                    dict(max_external_cost_usd_micros=1), dict(confirmed=False)]:
        assert api.post(path, headers=UI, json=body | invalid).status_code == 422
    pin = post(api, path, body)
    assert pin == post(api, path, body) and pin["graph"] == {"data": graph, "audio_intent": "AUDIBLE"}
    assert ok(api.get(path))["versions"] == [pin, old]
    run = path + "/run"
    for payload in [run_body(old) | {"review": GRANT}, run_body(pin),
                    run_body(pin) | {"review": GRANT | {"rights_confirmed": False}},
                    run_body(pin) | {"review": GRANT | {"audio_intent": "INTENTIONAL_SILENCE"}},
                    run_body(pin) | {"review": GRANT, "confirmed": False},
                    run_body(pin) | {"review": GRANT, "max_external_cost_usd_micros": 1}]:
        assert api.post(run, headers=UI, json=payload).status_code == 422
    valid = run_body(pin) | {"review": GRANT}
    assert api.post(run.replace("gaming", "food"), headers=UI, json=valid).status_code == 404
    assert api.post(run, headers=UI, json=valid | {"sha256": old["sha256"]}).status_code == 409
    with db.connect() as conn:
        assert not conn.scalar(select(func.count()).select_from(Job).where(Job.stage == studio_graph.STAGE))


def test_graph_concurrent_run_fence_restart_and_exact_review(story, saved):
    api, db, *_ = story
    settings, root, source, offer = saved
    path = root + "/workflow"
    run = path + "/run"
    graph = lane()
    one = post(api, path, offer(0) | {"graph": graph})
    next_graph = deepcopy(graph)
    next_graph["nodes"][1]["setting"] = "1"
    next_graph["revision"] += 1
    two = post(api, path, offer(1) | {"graph": next_graph})
    body = run_body(one) | {"review": GRANT}
    query = lambda pin: {k: pin[k] for k in ("version", "sha256")}
    with ThreadPoolExecutor(3) as pool:
        started = list(pool.map(lambda _: post(api, run, body), range(3)))
    assert started[0] == started[1] == started[2]
    export, parent = started[0]["job_id"], started[0]["review_job_id"]
    assert export != parent

    def execute(job):
        assert Worker(settings, db, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run(job_id=job) == 0

    execute(export)
    before = ok(api.get(run, params=query(one)))
    assert before["run_id"] == export and before["graph_run"]["job_id"] == parent
    assert before["review"] is None and before["attempts"] == 1
    queue = JobQueue(db)
    lost = queue.lease("crash", ResourceClass.CPU, job_id=parent)
    queue.start(lost)
    assert queue.reclaim_owned_by("crash", reason="interrupted", now=lost.expires_at-timedelta(days=1)) == [parent]
    with pytest.raises(LeaseLost):
        daily_episode.finish_graph(JobContext(lost, settings, db, "crash", None))
    with TestClient(create_app(settings)) as client:
        assert post(client, run, body)["review_job_id"] == parent
        execute(parent)
        waiting = ok(client.get(run, params=query(one)))
        assert waiting["graph_run"]["phase"] == "MASTER", waiting
        with db.connect() as conn:
            render = conn.scalar(select(Job.id).where(Job.stage == "s2.approval_render"))
        assert render
        execute(render)
    lease = queue.lease("resume", ResourceClass.CPU, job_id=parent, now=utcnow()+timedelta(seconds=5))
    queue.start(lease)
    result = daily_episode.finish_graph(JobContext(lease, settings, db, "resume", None))
    queue.complete(lease, result)
    with TestClient(create_app(settings)) as client:
        proof = ok(client.get(run, params=query(one)))
        ref = proof["review"]
        assert proof["graph_run"]["state"] == "COMPLETED" and proof["graph_run"]["phase"] == "READY"
        assert result["review"] == ref == waiting["review"]
        assert proof["graph_run"]["master"] == result["master"]
        master = f"/api/accounts/gaming/content-items/{ref['item_id']}/approval-renders/{result['master']}"
        media = client.get(master)
        assert media.status_code == 200 and media.content[4:8] == b"ftyp"
        with db.connect() as conn:
            assert sha256(media.content).hexdigest() == conn.scalar(select(Artifact.sha256).where(
                Artifact.id == result["master"], Artifact.content_item_id == ref["item_id"]))
        assert client.get(master.replace("gaming", "food")).status_code == 404
        assert post(client, run, body)["job_id"] == export
        assert ok(client.get(run, params=query(two)))["state"] == "NOT_STARTED"
        assert ok(client.get(path, params={"sources": True}))["sources"][0]["sha256"] == source["sha256"]
    with db.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(Job).where(Job.stage == studio_graph.STAGE)) == 1
        assert conn.scalar(select(func.count()).select_from(Job).where(Job.stage == "s2.approval_render")) == 1
        assert conn.execute(select(ContentItem.pipeline_run_id, ContentItem.current_edit_version_id,
                                   ContentItem.current_review_decision_id)).one() == (ref["run_id"], ref["edit_version_id"], None)
