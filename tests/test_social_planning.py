"""Publishing templates, atomic multi-account scheduling and replacement of unclaimed jobs."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from tests.loopback_client import TestClient
from sqlalchemy import select, update

from factory.backend.api.app import create_app
from factory.backend.core.ids import hash_payload
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Job
from factory.backend.review.service import ReviewError
from factory.backend.services import social_hub as hub, social_templates
from factory.backend.services.social_tables import batch_previews, requests
from master_helpers import UI
from test_social_hub import actor_overview, baseline, body, destination, env, run_job, schedule


def next_wall(env, timezone, hours):
    return (env.now + timedelta(hours=hours)).astimezone(ZoneInfo(timezone)).strftime("%Y-%m-%dT%H:%M")


def test_templates_are_account_scoped_optimistic_and_copied_to_jobs(env):
    link = destination(env)
    contents = {"platform": "X", "name": "Morning", "text": "Первый • First", "settings": {"reply_settings": "following"}}
    template = social_templates.save(env.engine, env.account, contents)
    assert social_templates.save(env.engine, env.account, contents) == template
    with pytest.raises(ReviewError, match="not found"):
        social_templates.archive(env.engine, env.accounts["food"], template["id"], 1)
    plan = body(env, link)
    plan["targets"][0].update(text=template["text"], settings=template["settings"])
    job, = schedule(env, plan)
    changes = {**contents, "id": template["id"], "expected_version": 1, "text": "Tomorrow"}
    version = social_templates.save(env.engine, env.account, changes)
    assert version["version"] == 2 and social_templates.save(env.engine, env.account, changes) == version
    with pytest.raises(ReviewError) as stale:
        social_templates.save(env.engine, env.account, {**changes, "text": "lost update"})
    assert stale.value.code == "SOCIAL_TEMPLATE_CONFLICT"
    social_templates.archive(env.engine, env.account, version["id"], 2)
    assert actor_overview(env)["templates"] == []
    new = social_templates.save(env.engine, env.account, {**contents, "text": "Updated"})
    assert new["id"] != template["id"] and new["version"] == 1
    result = run_job(env, job)
    assert (result["state"], result["text"], result["settings"]) == ("COMPLETED", contents["text"], contents["settings"])


def test_reschedule_is_atomic_fenced_and_replayable_after_restart(env):
    link = destination(env)
    plan = body(env, link, local_time=next_wall(env, env.timezone, 3))
    original_id, = schedule(env, plan)
    original, = actor_overview(env)["jobs"]
    change = {"request_id": str(uuid4()), "expected_manifest_sha256": original["manifest_sha256"],
              "timezone": env.timezone, "local_time": next_wall(env, env.timezone, 4)}
    def change_time(packet):
        return hub.reschedule(env.engine, env.paths, env.account, original_id, packet, env.timezone)
    with pytest.raises(ReviewError):
        change_time({**change, "expected_manifest_sha256": "0"*64})
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(change_time, [change, change]))
    assert results[0] == results[1] and results[0]["jobs"] != [original_id]
    assert schedule(env, plan) == [original_id]
    assert change_time(change) == results[0]
    with pytest.raises(ReviewError) as collision:
        change_time({**change, "local_time": next_wall(env, env.timezone, 5)})
    assert collision.value.code == "SOCIAL_REQUEST_CONFLICT"
    with pytest.raises(ReviewError) as superseded:
        change_time({**change, "request_id": str(uuid4())})
    assert superseded.value.code == "SOCIAL_RESCHEDULE_UNAVAILABLE"
    history = {j["id"]: j for j in actor_overview(env)["jobs"]}
    old, new = history[original_id], history[results[0]["jobs"][0]]
    assert old["state"] == "CANCELLED" and new["state"] == "QUEUED"
    assert old["manifest_sha256"] == original["manifest_sha256"] != new["manifest_sha256"]
    assert new["text"] == original["text"] and new["connection_id"] == original["connection_id"]
    assert old["events"][-1]["replacement_job_id"] == new["id"]


def test_reschedule_validates_rights_and_rolls_back_original_cancel(env):
    link = destination(env)
    job, = schedule(env, body(env, link, local_time=next_wall(env, env.timezone, 1)))
    old, = actor_overview(env)["jobs"]
    change = {"request_id": str(uuid4()), "expected_manifest_sha256": old["manifest_sha256"],
              "timezone":env.timezone, "local_time": next_wall(env, env.timezone, 2)}
    hub.revoke(env.engine, env.account, link["id"], 1)
    with pytest.raises(ReviewError) as denied:
        hub.reschedule(env.engine, env.paths, env.account, job, change, env.timezone)
    assert denied.value.code == "SOCIAL_GRANT_CHANGED" and actor_overview(env)["jobs"] == [old]


@pytest.mark.parametrize("change,code", [
    ("minute", "SOCIAL_SCHEDULE_IN_PAST"), ("zone", "SOCIAL_ACCOUNT_TIMEZONE_CHANGED"),
])
def test_writer_rechecks_time_after_media_io_and_preserves_original(env, monkeypatch, change, code):
    from factory.backend.database.base import make_session_factory
    from factory.backend.services.config_service import ConfigLevel, add_version, latest_version

    job, = schedule(env, body(env, destination(env), local_time=next_wall(env, env.timezone, 4)))
    original, = actor_overview(env)["jobs"]
    proposal = {"request_id": str(uuid4()), "expected_manifest_sha256": original["manifest_sha256"],
                "timezone": env.timezone, "local_time": next_wall(env, env.timezone, 1)}
    verify_master = hub._bound

    def after_media_read(*args):
        checked = verify_master(*args)
        if change == "minute":
            monkeypatch.setattr(hub, "utcnow", lambda: env.now + timedelta(hours=2))
        else:
            with make_session_factory(env.engine).begin() as session:
                config = deepcopy(latest_version(session, ConfigLevel.ACCOUNT, env.account).payload)
                config["account"]["timezone"] = "Europe/London"
                add_version(session, ConfigLevel.ACCOUNT, env.account, config)
        return checked

    monkeypatch.setattr(hub, "_bound", after_media_read)
    with pytest.raises(ReviewError) as refused:
        hub.reschedule(env.engine, env.paths, env.account, job, proposal, env.timezone)
    assert refused.value.code == code
    assert actor_overview(env)["jobs"] == [original]


def test_batch_routes_require_exact_preview_and_keep_account_boundaries(env):
    link = destination(env)
    with TestClient(create_app(env.settings), client=("127.0.0.1", 43000)) as client:
        timezone = client.get("/api/accounts/gaming/social").json()["timezone"]
        plan = body(env, link, timezone=timezone, local_time=next_wall(env, timezone, 1))
        entries = [{"slug":"gaming", "plan":plan}]
        def post(path, content):
            return client.post("/api/social/batches"+path, json=content, headers=UI)
        fingerprint = hash_payload({"mode": "MOCK_BATCH_V1", "entries": entries})
        assert post("", {"entries": entries, "preview_sha256": fingerprint}).json()["detail"]["code"] == "SOCIAL_BATCH_PREVIEW_REQUIRED"
        original = post("/preview", {"entries":entries})
        assert original.status_code == 200, original.text
        digest = original.json()["preview_sha256"]
        assert original.json()["entries"] == [{"slug":"gaming", "targets":1}]
        assert actor_overview(env)["jobs"] == []
        with write_transaction(env.engine) as conn:
            conn.execute(update(batch_previews).where(batch_previews.c.digest == digest)
                         .values(expires_at=env.now - timedelta(seconds=1)))
        assert post("", {"entries": entries, "preview_sha256": digest}).json()["detail"]["code"] == "SOCIAL_BATCH_PREVIEW_REQUIRED"
        assert post("/preview", {"entries": entries}).json()["preview_sha256"] == digest
        altered = deepcopy(entries)
        altered[0]["plan"]["targets"][0]["text"] = "Different text"
        assert post("", {"preview_sha256": digest, "entries":altered}).json()["detail"]["code"] == "SOCIAL_BATCH_CHANGED"
        assert post("/preview", {"entries":entries * 2}).status_code == 422
        mixed = entries + [{"slug":"food", "plan":deepcopy(plan)}]
        assert post("/preview", {"entries":mixed}).status_code in (404,409)
        hub.revoke(env.engine, env.account, link["id"], 1)
        assert post("", {"entries":entries,"preview_sha256":digest}).status_code == 409
        assert actor_overview(env)["jobs"] == []
        with env.engine.connect() as conn:
            assert not conn.execute(select(requests)).all()
        current = hub.link(env.engine, env.account, {"platform":"X","external_id":link["external_id"],
                           "scopes":link["scopes"],"label":link["label"],"expected_version":2})
        plan["targets"][0]["version"] = current["version"]
        checked = post("/preview", {"entries":entries}).json()["preview_sha256"]
        packet = {"entries": entries, "preview_sha256": checked}
        done = post("", packet)
        assert done.status_code == 200, done.text
        assert post("", packet).json() == done.json()
        assert len(actor_overview(env)["jobs"]) == 1


def test_wave_a_request_without_settings_retains_original_replay_digest(env):
    target = destination(env)
    request = body(env, target)
    old = schedule(env, request)
    with env.engine.connect() as conn:
        assert conn.scalar(select(requests.c.digest)) == hash_payload(request)
    assert schedule(env, request) == old


def test_atomic_cross_account_batch_rolls_back_first_plan_on_second_failure(env, tmp_path):
    from social_hub_helpers import make_social_master
    from factory.backend.services.config_service import resolve_for_account
    from sqlalchemy.orm import Session

    first = destination(env)
    account_b = env.accounts["food"]
    _, item, version, artifact, decision = make_social_master(env.settings, env.engine, account_b, tmp_path / "second")
    master_b = {"item_id": item["id"], "edit_id": version["id"], "artifact_id": artifact["id"],
                "decision_id": decision["id"], "rights_version": 1, "sha256": artifact["sha256"]}
    second = hub.link(env.engine, account_b, {"platform": "X", "external_id": "90807060",
                      "label": "Food", "scopes": first["scopes"]})
    entries = []
    with Session(env.engine) as session:
        for slug, dest, master in (("gaming", first, env.master), ("food", second, master_b)):
            zone = resolve_for_account(session, slug)[1].config.account.timezone
            plan = body(env, dest, timezone=zone, local_time=next_wall(env, zone, 2))
            entries.append({"slug": slug, "plan": {**plan, "master": master}})
    digest = hub.batch(env.engine, env.paths, entries)["preview_sha256"]
    hub.revoke(env.engine, account_b, second["id"], 1)
    with pytest.raises(ReviewError) as stale:
        hub.batch(env.engine, env.paths, entries, preview_sha256=digest)
    assert stale.value.code == "SOCIAL_GRANT_CHANGED"
    assert actor_overview(env)["jobs"] == hub.overview(env.engine, account_b, "UTC")["jobs"] == []
    second = hub.link(env.engine, account_b, {**second, "scopes": first["scopes"], "expected_version": 2})
    entries[1]["plan"]["targets"][0]["version"] = second["version"]
    digest = hub.batch(env.engine, env.paths, entries)["preview_sha256"]
    with ThreadPoolExecutor(max_workers=6) as pool:
        runs = list(pool.map(lambda _: hub.batch(env.engine, env.paths, entries, preview_sha256=digest), range(18)))
    assert all(run == runs[0] for run in runs)
    ids = [entry["jobs"][0] for entry in runs[0]["entries"]]
    assert len(set(ids)) == 2
    for entry, account, job_id in zip(entries, (env.account, account_b), ids, strict=True):
        saved, = hub.overview(env.engine, account, "UTC")["jobs"]
        assert (saved["id"], saved["item_id"]) == (job_id, entry["plan"]["master"]["item_id"])
