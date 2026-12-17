"""Two local stories about one original artwork, no commercial or publishing approval."""
from base64 import b64decode
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from factory.backend.creative.models import CreativeReference
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Job
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import daily_episode, social_daily as daily
from factory.backend.workers.context import JobContext
from test_creative_library import ROOT as CREATIVE_ROOT, UI, studio  # noqa: F401
from test_daily_slots import ROOT, paired, put


def artwork(api, account="gaming"):
    body = paired(api)
    image = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAkAAAAQCAIAAABLKsIUAAAAE0lEQVR4nGMwK7yCCzGMyg16OQA9xtUxofVp/gAAAABJRU5ErkJggg==")
    uri = CREATIVE_ROOT.replace("gaming", account) + "/references?media=image&rights=OWN"
    digest = api.post(uri, content=image, headers=UI).json()["digest"]
    body["automation"].update(
        monetization=dict(kind="OWN_PRODUCT", program="OWN_ARTWORK", mode="LOCAL_REHEARSAL",
                          product_sha256=digest, max_external_cost_usd_micros=0),
        partner_banner=dict(digest=digest, rights="OWN", evidence="Original artwork", start_s=4, end_s=6))
    return body


def test_product_grant_and_external_spend_fail_closed(studio):
    api, engine = studio
    body = artwork(api)
    policy = body["automation"]
    sku = policy["monetization"]
    for change in (
        {"partner_banner": None}, {"partner_banner": dict(policy["partner_banner"], rights="LICENSED")},
        {"rights": "LICENSED"}, {"monetization": dict(sku, product_sha256="b" * 64)},
        *({"monetization": dict(sku, max_external_cost_usd_micros=cap)} for cap in (1, -1, "0", False)),
    ):
        result = api.put(ROOT + "/profile", headers=UI, json=dict(body, automation=dict(policy, **change)))
        assert result.status_code == 422, result.text
    assert api.get(ROOT).json()["profile"]["version"] == 1
    saved = put(api, body)
    assert saved["automation"]["monetization"] == sku
    with write_transaction(engine) as conn:
        account = daily._account(conn, "gaming")
        conn.execute(CreativeReference.__table__.update().where(
            CreativeReference.account_id == account, CreativeReference.digest == sku["product_sha256"]).values(data=b"lost"))
    result = api.post(ROOT + "/episodes", headers=UI, json={"day": "2026-12-17", "expected_version": 2})
    assert result.status_code == 409 and "CUT_BANNER_INVALID_PNG" in result.text
    assert api.get(ROOT).json()["entries"] == []


def test_account_cannot_borrow_a_product_by_hash(studio):
    api, _ = studio
    body = artwork(api, "food")
    response = api.put(ROOT + "/profile", headers=UI, json=body)
    assert response.status_code == 409 and "CUT_BANNER_UNAVAILABLE" in response.text


def test_fixed_keys_can_cross_clock_order_and_expired_ticks_advance(studio, migrated, monkeypatch):
    api, engine = studio
    now = datetime(2026, 12, 17, tzinfo=timezone.utc)
    monkeypatch.setattr(daily, "utcnow", lambda: now)
    body = artwork(api)
    saved = put(api, body)
    swapped = put(api, dict(body, local_time="16:30", second_local_time="14:05", expected_version=2))
    queue = JobQueue(engine)
    now += timedelta(days=10)
    for slot, key in enumerate(("tick_job_id", "second_tick_job_id"), 1):
        assert swapped[key] != saved[key]
        lease = queue.lease("recovery", ResourceClass.CPU, now=now, job_id=swapped[key])
        queue.start(lease, now=now)
        assert lease.payload.get("slot", 1) == slot
        outcome = daily.tick(JobContext(lease, migrated, engine, "recovery", None))
        assert outcome == {"outcome": "BLOCKED", "reason": "DAILY_SLOT_EXPIRED"}
        queue.complete(lease, outcome, now=now)
    result = api.get(ROOT).json()
    assert result["entries"] == []
    with engine.connect() as conn:
        for index, key in enumerate(("tick_job_id", "second_tick_job_id"), 1):
            due, payload = conn.execute(select(Job.next_attempt_at, Job.payload).where(
                Job.id == result["profile"][key])).one()
            assert now < due < now + timedelta(hours=25) and payload.get("slot", 1) == index


def test_intro_only_reordering_and_repeated_actions_cannot_pass_as_new_stories():
    a = [dict(scene=s, dialogue=d, action=m) for s, d, m in (
        ("Forest", "Go", "run"), ("Creek", "Look", "watch"), ("Den", "Quiet", "sleep"))]
    b = [dict(scene=s, dialogue=d, action=m) for s, d, m in (
        ("Hill", "Up", "rise"), ("Summit", "Clouds", "fly"), ("Sky", "Morning", "float"))]
    assert daily_episode._distinct_story(b, a)
    assert not daily_episode._distinct_story([b[0], a[1], a[2]], a)
    for key in ("dialogue", "action", "scene"):
        assert not daily_episode._distinct_story([dict(x, **{key: y[key] + "!"}) for x, y in zip(b, reversed(a))], a)
