"""One graph, one trusted connection and one existing mock job, also after a lost response."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select, update

from factory.backend.creative.models import CreativeVersion
from factory.backend.database.models import AICall, Job
from factory.backend.jobs.control import set_kill_switch
from factory.backend.jobs.queue import JobQueue
from factory.backend.services import video_workflow as workflow
from test_studio_server_model import FOOD, ROOT, UI, execute, offline_only, ok, register, studio

VIDEO = ROOT.replace("/muse", "/video-workflows")
OTHER = VIDEO.replace("gaming", "food")


def graph(prompt="An empty shore"):
    nodes = [dict(id=str(uuid4()), kind=k, note=prompt if not i else "", setting="",
                  position={"x": i * 120, "y": 45}) for i, k in enumerate(("idea", "generate", "review"))]
    edges = [dict(source=a["id"], target=b["id"]) for a, b in zip(nodes, nodes[1:])]
    return dict(flow_id=str(uuid4()), revision=2, nodes=nodes[::-1], edges=edges[::-1], group=[])


def prepare(api, path=VIDEO):
    ok(api.post((ROOT if path == VIDEO else FOOD) + "/connect", headers=UI))
    connection = ok(api.get(path))["connections"][0]
    return dict(graph=graph(), connection_id=connection["id"], capability_sha256=connection["capability_sha256"])


def request(plan, local=None):
    data = dict(confirmed=True, sha256=plan["sha256"], max_cost_micros=0)
    if local is not None:
        data.update(timezone=plan["timezone"], local_at=local)
    return data


def post(api, path, body):
    return api.post(path, headers=UI, json=body)


def count(db, table):
    with db.connect() as conn:
        return conn.scalar(select(func.count()).select_from(table))


def test_checked_graph_is_immutable_and_does_not_authorize_execution(studio):
    api, db = studio
    assert ok(api.get(VIDEO))["connections"] == []
    data = prepare(api)
    saved = ok(post(api, VIDEO, data))
    assert saved == ok(post(api, VIDEO, data)) == ok(api.get(VIDEO + "/" + saved["id"]))
    assert saved["connection"]["model"] == "muse-video-2.0"
    assert saved["graph"] == data["graph"] and saved["job_id"] is None
    assert ok(api.get(VIDEO))["workflows"][0]["id"] == saved["id"]
    assert ok(api.get(OTHER))["workflows"] == []
    assert ok(api.get(ROOT + "/" + saved["doc"]))["job_id"] is None
    assert api.get(OTHER + "/" + saved["id"]).status_code == 404
    assert post(api, OTHER + "/" + saved["id"] + "/run", request(saved)).status_code == 404
    other = prepare(api, OTHER)
    assert other["capability_sha256"] != data["capability_sha256"]
    assert post(api, OTHER, data).status_code == 409
    before = count(db, CreativeVersion)
    changed = deepcopy(data)
    changed["graph"]["nodes"][-1]["note"] = "Clouds over hills"
    assert post(api, VIDEO, changed).status_code == 409
    assert count(db, CreativeVersion) == before  # no orphan Muse plan on conflicting save
    changed["graph"]["revision"] += 1
    second = ok(post(api, VIDEO, changed))
    assert second["id"] != saved["id"] and second["doc"] != saved["doc"]
    assert ok(api.get(VIDEO + "/" + saved["id"])) == saved
    assert not count(db, Job) and not count(db, AICall)


@pytest.mark.parametrize("scenario,server", [("lost", False), ("restart", True)])
def test_existing_rehearsal_conflict_pins_the_original_document(studio, scenario, server):
    api, db = studio
    body = prepare(api)
    if server:
        profile = register(api)
        conn = next(c for c in ok(api.get(VIDEO))["connections"] if c["id"] == profile["id"])
        body.update(connection_id=conn["id"], capability_sha256=conn["capability_sha256"])
    original = ok(post(api, ROOT, dict(prompt="An empty shore", scenario=scenario,
                                       server_id=body["connection_id"] if server else None)))
    before = count(db, CreativeVersion)
    for _ in range(2):
        response = post(api, VIDEO, body)
        assert response.status_code == 409
        assert response.json()["detail"] == dict(
            code="VIDEO_EXISTING_REHEARSAL", account_id=ok(api.get(VIDEO))["account_id"],
            doc=original["id"], doc_sha256=original["sha256"], capability_sha256=body["capability_sha256"],
            flow_id=body["graph"]["flow_id"], revision=body["graph"]["revision"])
    assert not ok(api.get(VIDEO))["workflows"]
    assert count(db, CreativeVersion) == before
    assert not count(db, Job) and not count(db, AICall)
    assert not ok(api.get(ROOT + "/" + original["id"]))["job_id"]
    assert api.get(FOOD + "/" + original["id"]).status_code == 404

    # An unverified historical record cannot provide a recovery link.
    with workflow.write_transaction(db) as tx:
        tx.execute(update(CreativeVersion).where(CreativeVersion.document_id == original["id"])
                   .values(digest="0" * 64))
    refused = post(api, VIDEO, body)
    assert refused.status_code == 409 and "doc" not in refused.json()["detail"]


def test_closed_graph_refuses_untrusted_and_malformed_nodes(studio):
    api, db = studio
    data = prepare(api)
    board = data["graph"]
    malformed = [dict(edges=board["edges"][:1] * 2), dict(group=[str(uuid4())]),
                 dict(revision=True), dict(handler="shell"), dict(revision=0)]
    for attrs in malformed:
        assert post(api, VIDEO, dict(data, graph=board | attrs)).status_code == 422
    for i, attrs in [(0, dict(kind="generate")), (1, dict(kind="publish")), (2, dict(note=" ")),
                     (0, dict(id=board["nodes"][1]["id"])), (1, dict(url="https://invalid.invalid")),
                     (1, dict(note="other")), (2, dict(note="a"*241)), (0, dict(setting="2"))]:
        broken = deepcopy(data)
        broken["graph"]["nodes"][i].update(attrs)
        assert post(api, VIDEO, broken).status_code == 422
    for extra in [dict(connection_id="meta-muse"), dict(provider="manual"), dict(model="d"),
                  dict(scenario="lost"), dict(price=0)]:
        assert post(api, VIDEO, data | extra).status_code == 422
    assert not count(db, Job) and not count(db, CreativeVersion)


def test_two_model_choices_and_legacy_start_share_one_job_per_input(studio):
    api, db = studio
    data = prepare(api)
    servers = [register(api, model=f"factory/model-{i}") for i in [1, 2]]
    profiles = {x["id"]: x for x in ok(api.get(VIDEO))["connections"]}
    assert len(profiles) == 3
    jobs = set()
    for server in servers:
        connection = profiles[server["id"]]
        body = dict(data, connection_id=connection["id"], capability_sha256=connection["capability_sha256"])
        plan = ok(post(api, VIDEO, body))
        assert plan["connection"] == connection and connection["model"] == server["model"]
        url = VIDEO + "/" + plan["id"] + "/run"
        doc = ROOT + "/" + plan["doc"]
        digest = ok(api.get(doc))["sha256"]
        def run(i):
            if i % 2:
                return ok(post(api, url, request(plan)))["job_id"]
            return ok(post(api, doc + "/run", dict(confirmed=True, sha256=digest)))["job_id"]
        with ThreadPoolExecutor(4) as pool:
            same = set(pool.map(run, range(6)))
        assert len(same) == 1
        jobs.update(same)
    assert len(jobs) == count(db, Job) == 2 and not count(db, AICall)
    assert post(api, OTHER, body).status_code == 404
    assert post(api, VIDEO, dict(data, connection_id=server["id"])).status_code == 409


def test_schedule_is_one_idempotent_intent_and_honours_the_account_clock(studio, monkeypatch):
    api, db = studio
    now = datetime(2031, 3, 5, 6, 59, tzinfo=timezone.utc)
    monkeypatch.setattr(workflow, "utcnow", lambda: now)
    monkeypatch.setattr(workflow.daily, "_timezone", lambda *_: "America/New_York")
    plan = ok(post(api, VIDEO, prepare(api)))
    path = VIDEO + "/" + plan["id"]
    run = path + "/run"
    body = request(plan, "2031-03-05T02:01")
    for minute in ("2031-03-05T01:58", "2031-03-09T02:10", "2031-11-02T01:45", "2031-03-05T25:00"):
        assert post(api, run, dict(body, local_at=minute)).status_code == 422
    for attrs in (dict(confirmed=1), dict(confirmed=False), dict(max_cost_micros=5), dict(max_cost_micros=False),
                  dict(timezone=None), dict(local_at=None), dict(not_before="now")):
        assert post(api, run, body | attrs).status_code == 422
    for attrs in (dict(timezone="UTC"), dict(sha256="f"*64)):
        assert post(api, run, body | attrs).status_code == 409
    set_kill_switch(db, True, actor="test")
    assert post(api, run, body).status_code == 409
    assert not count(db, Job)
    set_kill_switch(db, False, actor="test")
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(lambda _: ok(post(api, run, body)), range(3)))
    first = results[0]
    assert all(r == first for r in results)
    assert count(db, Job) == 1
    due = now + timedelta(minutes=2)
    assert first["scheduled_at"] == due.isoformat() and first["local_at"] == body["local_at"]
    assert ok(api.get(path)) == first
    assert post(api, run, request(plan)).status_code == 409
    assert post(api, run, dict(body, local_at="2031-03-05T02:02")).status_code == 409
    doc = ROOT + "/" + plan["doc"]
    same = ok(post(api, doc + "/run", dict(confirmed=True, sha256=ok(api.get(doc))["sha256"])))
    assert same["job_id"] == first["job_id"]
    queue = JobQueue(db)
    assert queue.lease("early", "CPU", now=due-timedelta(microseconds=1)) is None
    now = due + timedelta(minutes=1)
    assert ok(post(api, run, body)) == first
    assert queue.lease("on-time", "CPU", now=due).job_id == first["job_id"]
    assert not count(db, AICall)


@pytest.mark.parametrize("kind", [workflow.KIND, workflow.LAUNCH, "video_server", "missing_launch"])
def test_worker_rechecks_saved_inputs_before_first_submit(studio, migrated, kind):
    api, db = studio
    register(api)
    conn = ok(api.get(VIDEO))["connections"][0]
    saved = ok(post(api, VIDEO, dict(graph=graph(), connection_id=conn["id"],
                                    capability_sha256=conn["capability_sha256"])))
    job = ok(post(api, VIDEO + "/" + saved["id"] + "/run", request(saved)))["job_id"]
    with db.begin() as writer:
        if kind == "missing_launch":
            writer.execute(delete(CreativeVersion).where(CreativeVersion.kind == workflow.LAUNCH))
        else:
            writer.execute(update(CreativeVersion).where(CreativeVersion.kind == kind).values(digest="0"*64))
    execute(migrated, db, job)
    with db.connect() as reader:
        assert reader.scalar(select(Job.state).where(Job.id == job)) == "FAILED"
    assert not count(db, AICall)


def test_schedule_rechecks_zone_and_clock_before_submit(studio, migrated, monkeypatch):
    api, db = studio
    for i, zone in enumerate(["Asia/Tashkent", "Asia/Tokyo"]):
        monkeypatch.setattr(workflow.daily, "_timezone", lambda *_: "Asia/Tashkent")
        data = prepare(api)
        data["graph"]["nodes"][-1]["note"] += str(i)
        plan = ok(post(api, VIDEO, data))
        request_time = request(plan, "2090-02-02T14:10")
        job = ok(post(api, VIDEO + "/" + plan["id"] + "/run", request_time))["job_id"]
        monkeypatch.setattr(workflow.daily, "_timezone", lambda *_, zone=zone: zone)
        # Simulate an incorrectly advanced queue clock. The worker must still refuse it.
        execute(migrated, db, job)
        with db.connect() as reader:
            message = reader.scalar(select(Job.last_error).where(Job.id == job))
            assert ("VIDEO_TIMEZONE_CHANGED" if i else "VIDEO_SCHEDULE_CHANGED") in message
    assert not count(db, AICall)


@pytest.mark.parametrize("zone,minute", [
    ("Asia/Tashkent", "0001-01-01T00:00"),
    ("America/New_York", "9999-12-31T23:59"),
])
def test_time_overflow_is_rejected_without_claiming_intent(studio, monkeypatch, zone, minute):
    api, db = studio
    monkeypatch.setattr(workflow.daily, "_timezone", lambda *_: zone)
    plan = ok(post(api, VIDEO, prepare(api)))
    url = VIDEO + "/" + plan["id"] + "/run"
    before = count(db, CreativeVersion)
    assert post(api, url, request(plan, minute)).status_code == 422
    assert count(db, CreativeVersion) == before and not count(db, Job)


def test_cancel_before_due_preserves_original_job(studio):
    api, db = studio
    plan = ok(post(api, VIDEO, prepare(api)))
    url = VIDEO + "/" + plan["id"] + "/run"
    body = request(plan, "2090-02-02T14:10")
    result = ok(post(api, url, body))
    assert JobQueue(db).cancel(result["job_id"])
    assert ok(post(api, url, body)) == result
    assert not count(db, AICall) and count(db, Job) == 1
