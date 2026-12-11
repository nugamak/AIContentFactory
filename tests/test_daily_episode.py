from datetime import datetime, timezone
from uuid import uuid4

import pytest
from alembic import command
from sqlalchemy import select

from factory.backend.core.ids import hash_payload
from factory.backend.database.migrate import alembic_config
from factory.backend.database.models import Job
from factory.backend.jobs.queue import JobQueue, LeaseLost
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import daily_episode, social_daily
from factory.backend.workers.context import JobContext, ResourceUnavailable
from test_creative_library import ROOT, UI, character, plan, studio  # noqa: F401


ROOT_DAILY = "/api/accounts/gaming/social/daily"


def build_profile(api, *, timer="15:01"):
    actor, _ = character(api, avatar_voice="piper-denis-ru/1")
    key = str(uuid4())
    p = plan(actor)
    p["language"] = "ru"
    assert api.put(f"{ROOT}/plans/{key}?expected=0", headers=UI, json=p).status_code == 200
    result = api.put(ROOT_DAILY + "/profile", headers=UI, json={
        "expected_version": 0, "plan_id": key, "plan_version": 1, "local_time": timer, "enabled": True,
        "automation": {"rights": "OWN", "evidence": "Owned original fictional production", "captions": True},
    })
    assert result.status_code == 200, result.text
    return result.json()


def test_scheduled_episode_reuses_same_job_after_lost_start_response(studio, migrated, monkeypatch):
    api, engine = studio
    clock = datetime(2026, 12, 11, 0, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(social_daily, "utcnow", lambda: clock)
    saved = build_profile(api)
    queue = JobQueue(engine)
    with engine.connect() as conn:
        scheduled = conn.scalar(select(Job.next_attempt_at).where(Job.id == saved["tick_job_id"]))
    clock = scheduled
    lease = queue.lease("tick", ResourceClass.CPU, now=clock, job_id=saved["tick_job_id"])
    queue.start(lease, now=clock)
    result = social_daily.tick(JobContext(lease, migrated, engine, "tick", None))
    queue.complete(lease, result, now=clock)
    assert "preview_job_id" not in result
    dto = api.get(ROOT_DAILY + "/episodes").json()["episodes"]
    assert len(dto) == 1 and dto[0]["job_id"] == result["episode_job_id"]
    day = api.get(ROOT_DAILY).json()["entries"][0]["day"]
    for _ in range(2):
        response = api.post(ROOT_DAILY + "/episodes", headers=UI, json={"day": day, "expected_version": 1})
        assert response.json() == {"job_id": result["episode_job_id"]}
    assert api.get(ROOT_DAILY.replace("gaming", "food") + "/episodes").json() == {"episodes": []}


@pytest.mark.parametrize("interrupt", [None, "cancel", "pause"])
def test_generated_plan_is_pinned_before_scenes_and_survives_reclaim(studio, migrated, monkeypatch, interrupt):
    api, engine = studio
    build_profile(api)
    body = {"day": "2026-12-11", "expected_version": 1}
    job = api.post(ROOT_DAILY + "/episodes", headers=UI, json=body).json()["job_id"]
    entry = api.get(ROOT_DAILY).json()["entries"][0]
    original = social_daily.production_packet(engine, "gaming", entry["id"])
    queue = JobQueue(engine, retry_base_s=0)
    lease = queue.lease("first", ResourceClass.CPU, job_id=job)
    queue.start(lease)
    original_shots = [{"scene":"Мастерская", "action":"Действие " + word, "dialogue":"Готово " + word}
                      for word in ("раз", "два", "три")]
    proposal = {"shots": original_shots, "proposal_sha256": hash_payload(original_shots)}
    settings = migrated.model_copy(update={"comfy_local_port": 19293})
    state = {"phase":"SCRIPT", "scenes":{}, "lines":{}, "script_job": "pinned-script"}
    daily_episode._freeze(JobContext(lease, settings, engine, "first", None), state, original, proposal)
    generated = social_daily.production_packet(engine, "gaming", entry["id"])
    assert generated["plan_id"] != original["plan_id"]
    assert [s["dialogue"] for s in generated["shots"]] == [s["dialogue"] for s in original_shots]
    assert queue.reclaim_owned_by("first", reason="verified process went away") == [job]
    resumed = queue.lease("second", ResourceClass.CPU, job_id=job)
    queue.start(resumed)
    if interrupt:
        original_enqueue = daily_episode.daily_comfy.enqueue

        def enqueue_after_interrupt(*args, **kwargs):
            if interrupt == "cancel":
                assert queue.cancel(job)
            else:
                profile = api.get(ROOT_DAILY).json()["profile"]
                settings = {key: profile[key] for key in ("plan_id", "plan_version", "local_time", "automation")}
                assert api.put(ROOT_DAILY + "/profile", headers=UI, json={
                    **settings, "enabled": False, "expected_version": 1,
                }).status_code == 200
            return original_enqueue(*args, **kwargs)

        monkeypatch.setattr(daily_episode.daily_comfy, "enqueue", enqueue_after_interrupt)
        with pytest.raises(LeaseLost if interrupt == "cancel" else ResourceUnavailable):
            daily_episode.run(JobContext(resumed, settings, engine, "second", None))
        with engine.connect() as conn:
            assert conn.scalar(select(Job.id).where(Job.stage == "creative.daily.comfy")) is None
        return
    # No provider response has been generated. The real queue persists three distinct jobs and waits.
    with pytest.raises(ResourceUnavailable, match="EPISODE_WAITING_SCENES"):
        daily_episode.run(JobContext(resumed, settings, engine, "second", None))
    queue.defer(resumed, 0, reason="EPISODE_WAITING_SCENES")
    resumed = queue.lease("third", ResourceClass.CPU, job_id=job)
    queue.start(resumed)
    with pytest.raises(ResourceUnavailable, match="EPISODE_WAITING_SCENES"):
        daily_episode.run(JobContext(resumed, settings, engine, "third", None))
    with engine.connect() as conn:
        generated_jobs = list(conn.scalars(select(Job.payload).where(Job.stage == "creative.daily.comfy")))
    assert len(generated_jobs) == 3
    assert {s["packet_sha256"] for s in generated_jobs} == {generated["packet_sha256"]}
    assert len({s["request"]["prompt_id"] for s in generated_jobs}) == 3


def test_pausing_saved_profile_blocks_new_steps_and_resumes_same_episode(studio, migrated):
    api, engine = studio
    build_profile(api)
    day = {"day": "2026-12-11", "expected_version": 1}
    job = api.post(ROOT_DAILY + "/episodes", headers=UI, json=day).json()["job_id"]
    profile = api.get(ROOT_DAILY).json()["profile"]
    body = {key: profile[key] for key in ("plan_id", "plan_version", "local_time", "automation")}
    queue = JobQueue(engine)
    assert api.put(ROOT_DAILY + "/profile", headers=UI,
                   json={**body, "enabled": False, "expected_version": 1}).status_code == 200
    paused = queue.lease("paused", ResourceClass.CPU, job_id=job)
    queue.start(paused)
    with pytest.raises(ResourceUnavailable, match="EPISODE_PROFILE_PAUSED"):
        daily_episode.run(JobContext(paused, migrated, engine, "paused", None))
    queue.defer(paused, 0, reason="EPISODE_PROFILE_PAUSED")
    assert api.put(ROOT_DAILY + "/profile", headers=UI,
                   json={**body, "enabled": True, "expected_version": 2}).status_code == 200
    resumed = queue.lease("resumed", ResourceClass.CPU, job_id=job)
    queue.start(resumed)
    settings = migrated.model_copy(update={"comfy_local_port": None})
    with pytest.raises(ResourceUnavailable, match="EPISODE_LOCAL_GPU_REQUIRED"):
        daily_episode.run(JobContext(resumed, settings, engine, "resumed", None))
    episodes = api.get(ROOT_DAILY + "/episodes").json()["episodes"]
    assert [episode["job_id"] for episode in episodes] == [job]


def test_downgrade_preserves_saved_episode_policy(studio, migrated):
    api, engine = studio
    build_profile(api)
    profile = api.get(ROOT_DAILY).json()["profile"]
    cfg = alembic_config(migrated.db_url)
    with pytest.raises(RuntimeError, match="Cannot discard"):
        command.downgrade(cfg, "0023")
    assert api.get(ROOT_DAILY).json()["profile"] == profile
    with engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one() == "0024"
