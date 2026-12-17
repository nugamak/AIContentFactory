"""Check the real Daily scheduler, SQL version store and queue. No model or posting."""
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from factory.backend.core.ids import hash_payload
from factory.backend.creative.models import CreativeReference, CreativeVersion
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Job
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.states import ResourceClass
from factory.backend.review.service import ReviewError
from factory.backend.services import social_daily as daily, story_workflow as workflow
from factory.backend.workers.context import JobContext
from test_creative_library import UI, studio  # noqa: F401
from test_daily_owned_artwork import artwork
from test_daily_slots import ROOT, put

URL = ROOT + "/story-workflow"


def quote(api):
    resp = api.get(URL)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["document"]["max_external_cost_usd_micros"] == 0
    return dict(steps=data["document"]["steps"], quote_sha256=data["quote_sha256"],
                max_external_cost_usd_micros=0, confirmed=True)


def test_confirm_manual_and_two_ticks_share_one_immutable_template(studio, migrated, monkeypatch):
    api, engine = studio
    now = datetime(2026, 12, 17, tzinfo=timezone.utc)
    monkeypatch.setattr(daily, "utcnow", lambda: now)
    body = artwork(api)
    saved = put(api, body)
    req = quote(api)
    result = api.post(URL, headers=UI, json=req)
    assert result.status_code == 200, result.text
    pin = result.json()
    assert pin["version"] == 1
    assert api.post(URL, headers=UI, json=req).json() == pin
    assert not api.get(ROOT).json()["entries"]
    manual = dict(day="2026-12-18", expected_version=2, workflow_sha256=pin["sha256"])
    assert api.post(ROOT+"/episodes", headers=UI, json=dict(manual, workflow_sha256="b"*64)).status_code == 409
    assert not api.get(ROOT).json()["entries"]
    job = api.post(ROOT+"/episodes", headers=UI, json=manual).json()["job_id"]
    assert api.post(ROOT+"/episodes", headers=UI, json=manual).json() == {"job_id": job}
    entry, = api.get(ROOT).json()["entries"]
    url = ROOT + "/entries/" + entry["id"] + "/project-context.json"
    assert api.get(url.replace("gaming", "food")).status_code == 404
    response = api.get(url)
    assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
    context = response.json()
    assert context["workflow"] == pin and context["stage"] == "TEMPLATE"
    assert context["context_sha256"] == hash_payload({k:v for k,v in context.items() if k != "context_sha256"})
    assert context["product"]["sha256"] == body["automation"]["partner_banner"]["digest"]
    assert context["input_plan"]["sha256"] == context["plan"]["sha256"]
    assert len(context["shots"]) == 3 and context["cast"][0]["version"] == 1
    assert len({shot["scene_id"] for shot in context["shots"]}) == 3
    assert "evidence" not in response.text and "Original artwork" not in response.text
    assert context["publication_authorized"] is context["external_transfer_authorized"] is False
    jobs = {job}
    queue = JobQueue(engine)
    for k in ("tick_job_id", "second_tick_job_id"):
        with engine.connect() as conn:
            now = conn.scalar(select(Job.next_attempt_at).where(Job.id == saved[k]))
        lease = queue.lease("clock", ResourceClass.CPU, now=now, job_id=saved[k])
        queue.start(lease, now=now)
        response = daily.tick(JobContext(lease, migrated, engine, "clock", None))
        jobs.add(response["episode_job_id"])
        queue.complete(lease, response, now=now)
    assert len(jobs) == 3
    assert api.get(URL).json()["current"] == pin
    changed = dict(body, expected_version=2, local_time="14:06")
    put(api, changed)
    assert api.post(URL, headers=UI, json=req).status_code == 409
    assert api.get(URL).json()["current"] is None
    newer = api.post(URL, headers=UI, json=quote(api)).json()
    assert newer["version"] == 2 and newer["sha256"] != pin["sha256"]
    assert api.get(url).json() == context
    with engine.connect() as conn:
        for payload in conn.scalars(select(Job.payload).where(Job.id.in_(jobs))):
            assert payload["brief"]["story_workflow"] == pin
            workflow.verify_job(conn, payload)
            with pytest.raises(ReviewError, match="DAILY_WORKFLOW_STALE"):
                workflow.verify_job(conn, dict(payload, policy={}))
        assert len(conn.execute(select(CreativeVersion).where(CreativeVersion.kind == workflow.KIND)).all()) == 2
    with write_transaction(engine) as conn:
        conn.execute(CreativeReference.__table__.update().values(data=b"corrupt"))
    assert api.get(url).status_code == 409


def test_reject_cross_account_unsafe_blocks_cost_or_changed_inputs(studio):
    api, engine = studio
    body = artwork(api)
    put(api, body)
    req = quote(api)
    for extra in (dict(steps=list(reversed(req["steps"]))), dict(confirmed=False), dict(tool="shell"),
                  dict(max_external_cost_usd_micros=1), dict(max_external_cost_usd_micros=False)):
        assert api.post(URL, headers=UI, json=dict(req, **extra)).status_code == 422
    assert api.post(URL.replace("gaming", "food"), headers=UI, json=req).status_code == 422
    with write_transaction(engine) as conn:
        conn.execute(CreativeReference.__table__.update().values(data=b"corrupt"))
    assert api.post(URL, headers=UI, json=req).status_code == 409
    assert api.get(ROOT).json()["entries"] == []


def test_no_arbitrary_reference_or_duration_in_projection(studio):
    api, engine = studio
    profile = put(api, artwork(api))
    with engine.connect() as conn:
        owner = daily._account(conn, "gaming")
        frozen = daily._plan(conn, owner, profile["plan_id"], profile["plan_version"])
    for args in (dict(end_s=2), dict(references=[{"media": "image"}]), dict(operation="remote")):
        shot = frozen["document"]["shots"][0]
        before = shot.copy()
        shot.update(args)
        with pytest.raises(ReviewError, match="UNSUPPORTED_TEMPLATE"):
            workflow._document(owner, profile, frozen)
        shot.update(before)
