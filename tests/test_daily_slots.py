"""Integration checks for opt-in Daily rehearsal. No external accounts or payments."""
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import subprocess

import pytest
from alembic import command
from sqlalchemy import select

from factory.backend.core.ffmpeg import encoding_binary
from factory.backend.core.ids import hash_payload
from factory.backend.database.base import write_transaction
from factory.backend.database.migrate import alembic_config
from factory.backend.database.models import Job
from factory.backend.jobs.queue import JobQueue
from factory.backend.jobs.states import ResourceClass
from factory.backend.services import daily_episode, social_daily as daily
from factory.backend.workers.context import JobContext
from test_creative_library import ROOT as CREATIVE_ROOT, UI, studio  # noqa: F401
from test_creative_reference_cut import story  # noqa: F401
from test_daily_assembly import request_for
from test_pipeline_prepare import media_settings, tools_or_skip
from test_daily_episode import ROOT_DAILY as ROOT, build_profile

PILOT = {"mode": "LOCAL_REHEARSAL", "kind": "AFFILIATE", "program": "VK_ADBLOGGER_OZON"}


def paired(api):
    first = build_profile(api, timer="14:05", wan=daily_episode.daily_comfy.DETAIL)
    return dict(plan_id=first["plan_id"], plan_version=1, expected_version=1, enabled=True,
                local_time="14:05", second_local_time="16:30", topics=["Шар", "Лиса"],
                automation=dict(first["automation"], continuity="wan-linked/4", monetization=PILOT))


def put(api, body):
    result = api.put(ROOT + "/profile", headers=UI, json=body)
    assert result.status_code == 200, result.text
    return result.json()


def test_pair_resume_replay_and_pause(studio, migrated, monkeypatch):
    api, engine = studio
    now = datetime(2026, 12, 17, tzinfo=timezone.utc)
    monkeypatch.setattr(daily, "utcnow", lambda: now)
    body = paired(api)
    saved = put(api, body)
    assert put(api, body) == saved
    ids = saved["tick_job_id"], saved["second_tick_job_id"]
    assert ids[0] != ids[1]
    dashboard = api.get("/api/accounts/gaming/social/autopilot").json()["daily"]
    assert [s["time"] for s in dashboard["slots"]] == ["14:05", "16:30"]
    parents = []
    for slot, identity in enumerate(ids, 1):
        with engine.connect() as conn:
            now, packet = conn.execute(select(Job.next_attempt_at, Job.payload).where(Job.id == identity)).one()
        assert packet.get("slot", 1) == slot
        if slot == 1:
            assert "slot" not in packet
        queue = JobQueue(engine, retry_base_s=0)
        lease = queue.lease("first", ResourceClass.CPU, now=now, job_id=identity)
        queue.start(lease, now=now)
        ctx = JobContext(lease, migrated, engine, "first", None)
        with monkeypatch.context() as m:
            m.setattr(daily, "kill_switch_engaged", lambda conn: True)
            with pytest.raises(daily.ReviewError, match="SOCIAL_FACTORY_STOPPED"):
                daily.tick(ctx)
        result = daily.tick(ctx)
        parents.append(result["episode_job_id"])
        # A committed handoff survives loss of its worker before queue.complete.
        assert queue.reclaim_owned_by("first", reason="lost acknowledgement", now=now) == [identity]
        engine.dispose()
        queue = JobQueue(engine, retry_base_s=0)
        replay = queue.lease("next", ResourceClass.CPU, now=now, job_id=identity)
        queue.start(replay, now=now)
        stale = daily.tick(JobContext(replay, migrated, engine, "next", None))
        assert stale == {"outcome": "PROFILE_CHANGED"}
        queue.complete(replay, stale, now=now)
    assert len(set(parents)) == 2
    rows = api.get(ROOT).json()["entries"]
    assert len(rows) == 2 and rows[0]["day"] == rows[1]["day"]
    assert [(r["slot"], r["brief"]["topic"]) for r in rows] == [(2, "Лиса"), (1, "Шар")]
    assert all(r["brief"]["monetization"] == PILOT for r in rows)
    assert len({r["brief"]["key"] for r in rows}) == 2
    assert api.get(ROOT.replace("gaming", "food")).json()["entries"] == []
    resp = api.post(ROOT + "/episodes", headers=UI, json={"day": rows[0]["day"], "expected_version": 2})
    assert resp.json() == {"job_id": parents[0]}
    assert {r["job_id"] for r in api.get(ROOT + "/episodes").json()["episodes"]} == set(parents)
    with pytest.raises(daily.ReviewError, match="DAILY_REHEARSAL_REVIEW_ONLY"):
        daily.bind_master(engine, None, "gaming", rows[0]["id"], {})
    future = api.get(ROOT).json()["profile"]
    paused = put(api, dict(body, enabled=False, expected_version=2))
    assert paused["tick_job_id"] is paused["second_tick_job_id"] is None
    with engine.connect() as conn:
        states = conn.scalars(select(Job.state).where(Job.id.in_([future["tick_job_id"], future["second_tick_job_id"]])))
        assert list(states) == ["CANCELLED", "CANCELLED"]
    # Even removing the feature cannot authorize a lossy downgrade of its history.
    put(api, dict(body, enabled=False, expected_version=3, second_local_time=None, automation=None))
    with pytest.raises(RuntimeError, match="Cannot discard a second Daily"):
        command.downgrade(alembic_config(migrated.db_url), "0025")
    assert api.get(ROOT).json()["entries"] == rows


def test_rehearsal_gates_and_immutable_layer(studio):
    api, engine = studio
    body = paired(api)
    for change in ({"topics": ["Лиса", "ЛИ-СА!"]}, {"topics": ["one"]}, {"topics": ["ok", "https://invalid"]},
                   {"second_local_time": "14:05"}, {"second_local_time": "07:00"}, {"second_local_time": None},
                   {"automation": None}, {"automation": dict(body["automation"], monetization=dict(PILOT, mode="LIVE"))},
                   {"automation": dict(body["automation"], monetization=dict(PILOT, rate=1))}):
        assert api.put(ROOT + "/profile", headers=UI, json=dict(body, **change)).status_code == 422
    assert api.get(ROOT).json()["profile"]["version"] == 1
    banner = dict(digest="a" * 64, rights="OWN", evidence="synthetic layer", start_s=4, end_s=6,
                  width_percent=65, motion="slide-fade-v1", color_recipe="review-sdr-v1")
    body["automation"]["partner_banner"] = banner
    configured = put(api, body)
    assert configured["automation"]["partner_banner"] == banner
    legacy = dict(body, expected_version=2)
    del legacy["second_local_time"]
    legacy["automation"] = dict(body["automation"])
    del legacy["automation"]["monetization"]
    assert api.put(ROOT + "/profile", headers=UI, json=legacy).status_code == 422
    assert api.get(ROOT).json()["profile"] == configured


def test_first_slot_roundtrip_and_legacy_tick(studio, migrated):
    api, engine = studio
    saved = build_profile(api)
    item = api.post(ROOT + "/episodes", headers=UI, json={"day": "2026-12-17", "expected_version": 1})
    assert item.status_code == 200
    before = api.get(ROOT).json()
    cfg = alembic_config(migrated.db_url)
    command.downgrade(cfg, "0025")
    with engine.connect() as conn:
        assert conn.exec_driver_sql("select tick_job_id from social_daily_profiles").scalar_one() == saved["tick_job_id"]
        assert conn.exec_driver_sql("select id from social_daily_entries").scalar_one() == before["entries"][0]["id"]
    command.upgrade(cfg, "head")
    assert api.get(ROOT).json() == before
    with engine.connect() as conn:
        assert conn.exec_driver_sql("pragma foreign_key_check").all() == []
        assert conn.exec_driver_sql("pragma integrity_check").scalar_one() == "ok"


def test_two_second_mp4_is_not_a_banner_or_an_insert(story, migrated, tmp_path):
    api, engine, *_ = story
    path = tmp_path / "synthetic.mp4"
    binary = encoding_binary(tools_or_skip(media_settings(migrated)).ffmpeg, "ffmpeg")
    subprocess.run([binary, "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x96:r=24:d=2",
                    "-c:v", "libx264", "-threads", "1", "-pix_fmt", "yuv420p", str(path)], check=True)
    data = path.read_bytes()
    target = CREATIVE_ROOT + "/references?rights=OWN&media="
    assert api.post(target + "image", headers=UI, content=data).status_code == 422
    video = api.post(target + "video", headers=UI, content=data)
    assert video.status_code == 200 and video.json()["digest"] == sha256(data).hexdigest()
    root, body = request_for(story)
    grant = dict(digest=video.json()["digest"], rights="OWN", evidence="test chart", start_s=4, end_s=6)
    result = api.post(root, headers=UI, json=dict(body, partner_banner=grant))
    assert result.json()["detail"]["code"] == "CUT_BANNER_UNAVAILABLE"
    assert api.post(root, headers=UI, json=dict(body, video_insert=grant)).status_code == 422
    with engine.connect() as conn:
        assert not conn.scalar(select(Job.id).where(Job.stage == daily_episode.daily_assembly.STAGE))


def test_repeated_dialogue_is_rejected_before_render_even_with_a_new_proposal_id(studio, migrated):
    api, engine = studio
    profile = put(api, paired(api))
    day = datetime(2026, 12, 17).date()
    queue = JobQueue(engine)
    original = {}
    with write_transaction(engine) as conn:
        account = daily._account(conn, "gaming")
        for slot in (1, 2):
            entry = daily._new_entry(conn, account, profile, day, profile["timezone"], slot)
            job = daily_episode.enqueue_in_profile(conn, account, "gaming", entry, profile)
            original[slot] = (job, entry)
    for slot, (job, entry) in original.items():
        lease = queue.lease("freeze", ResourceClass.CPU, job_id=job)
        queue.start(lease)
        packet = daily.production_packet(engine, "gaming", entry["id"])
        ctx = JobContext(lease, migrated, engine, "freeze", None)
        shots = [dict(scene="Лес", action="Утро " + word, dialogue="Сцена " + word + ("." if slot == 1 else "!"))
                 for word in ("раз", "два", "три")]
        proposal = dict(continuity="wan-linked/1", topic=entry["brief"]["topic"], shots=shots,
                        visual=dict(subject="Autumn light", setting="Hill", cues=["Sunrise", "Rain", "Clouds"]))
        proposal["proposal_sha256"] = hash_payload(proposal)
        if slot == 1:
            daily_episode._freeze(ctx, {}, packet, proposal)
            assert daily.production_packet(engine, "gaming", entry["id"])["plan_id"] != packet["plan_id"]
        else:
            with pytest.raises(daily.ReviewError, match="EPISODE_SCRIPT_REPEATED"):
                daily_episode._freeze(ctx, {}, packet, proposal)
            assert daily.production_packet(engine, "gaming", entry["id"]) == packet
    with engine.connect() as conn:
        assert not conn.scalar(select(Job.id).where(Job.stage == daily_episode.comfy_wire.STAGE))


@pytest.mark.parametrize(("day", "missing"), [
    ("2026-03-08", "02:30"),  # skipped
    ("2026-11-01", "01:30"),  # ambiguous
])
def test_one_dst_exception_does_not_skip_the_other_slot(studio, day, missing):
    api, engine = studio
    profile = put(api, paired(api))
    clock = datetime.fromisoformat(day + "T04:00:00+00:00")
    candidate = dict(profile, timezone="America/New_York", local_time=missing, second_local_time="09:00")
    with write_transaction(engine) as conn:
        account = daily._account(conn, "gaming")
        a = daily._next_tick(conn, account, candidate, clock)
        b = daily._next_tick(conn, account, candidate, clock, 2)
        jobs = dict(conn.execute(select(Job.id, Job.payload).where(Job.id.in_([a, b]))).all())
    assert jobs[b]["day"] == day
    assert jobs[a]["day"] == str(date.fromisoformat(day) + timedelta(days=1))


def test_history_keeps_both_slots_at_the_date_cursor(studio):
    api, engine = studio
    profile = put(api, paired(api))
    first = date(2026, 12, 17)
    with write_transaction(engine) as conn:
        account = daily._account(conn, "gaming")
        for offset in range(51):
            day = first + timedelta(days=offset)
            for slot in (1, 2):
                daily._new_entry(conn, account, profile, day, profile["timezone"], slot)
    fresh = api.get(ROOT).json()["entries"]
    assert len(fresh) == 100
    older = api.get(ROOT, params={"before": fresh[-1]["day"]}).json()["entries"]
    assert [(row["day"], row["slot"]) for row in older] == [(str(first), 2), (str(first), 1)]
    assert len({row["id"] for row in fresh + older}) == 102
