"""Offline daily preparation and explicit handoff to the existing Review + mock Social Hub."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from hashlib import sha256
from threading import Event
from types import SimpleNamespace
from uuid import uuid4

import pytest
from tests.loopback_client import TestClient
from sqlalchemy import func, select

from factory.backend.api.app import create_app
from factory.backend.database.base import make_engine, make_session_factory, write_transaction
from factory.backend.database.models import ContentItem, Job
from factory.backend.jobs.queue import JobQueue, LeaseLost
from factory.backend.jobs.states import ResourceClass
from factory.backend.review.service import ReviewError, review
from factory.backend.services import social_daily as daily
from factory.backend.services.config_service import seed_from_files
from factory.backend.services.social_daily_tables import entries, profiles
from factory.backend.workers.runner import Worker
from master_helpers import UI, file_of, flip
from test_creative_library import plan
from test_social_hub import baseline, env, destination, body, schedule, run_job  # shared isolated master fixture
from test_pipeline_prepare import media_settings
from tests.activation_helpers import activation_settings

DAY = date(2027, 1, 4)


def api_daily(slug):
    return f"/api/accounts/{slug}/social/daily"


def ok(response):
    assert response.status_code < 300, response.text
    return response.json()


def creative(client, slug, *, person="fictional", consent=None):
    root = f"/api/accounts/{slug}/creative-library"
    key, sheet = str(uuid4()), str(uuid4())
    if consent:
        ok(client.put(f"{root}/consents/{consent}?expected=0", headers=UI,
                      json={"subject": key, "status": "ACTIVE", "evidence": "Local planning permission"}))
    ok(client.put(f"{root}/characters/{key}?expected=0", headers=UI, json={
        "name": f"Cast {slug}", "person": person, "consent": consent, "traits": {"iris_hues": slug}}))
    script = plan(key)
    script.update(name=f"Story {slug}", goal=f"Show {slug}")
    ok(client.put(f"{root}/plans/{sheet}?expected=0", headers=UI, json=script))
    return key, sheet


def configure(client, slug, sheet, **options):
    data = {"expected_version": 0, "plan_id": sheet, "plan_version": 1, "local_time": "12:15",
            "enabled": True, "topics": ["Opening scene", "Change the angle"], **options}
    return ok(client.put(api_daily(slug) + "/profile", headers=UI, json=data))


def prepare(client, slug, day=DAY):
    return ok(client.post(api_daily(slug) + "/prepare", headers=UI, json={"day": str(day), "expected_version": 1}))


def test_daily_stage_uses_frozen_revision_and_pinned_cast(env):
    with TestClient(create_app(env.settings)) as api:
        primary, sheet = creative(api, "gaming")
        secondary, _ = creative(api, "gaming")
        root = "/api/accounts/gaming/creative-library"
        doc = f"{root}/documents/plan/{sheet}"
        old = ok(api.get(doc + "?version=1"))
        body = plan(primary)
        body["second_character"] = {"id": secondary, "version": 1}
        body["shots"][0]["stage"] = {
            "primary": {"x": -2, "z": 0}, "secondary": {"x": 1, "z": 0},
            "camera": {"x": 0, "z": 1}, "prop": {"x": 2, "z": -1},
            "focus": "secondary", "prop_name": "Bookshelf"}
        new = ok(api.put(f"{root}/plans/{sheet}?expected=1", headers=UI, json=body))
        configure(api, "gaming", sheet, plan_version=2)
        entry = prepare(api, "gaming")
        packet = ok(api.get(api_daily("gaming") + f"/entries/{entry['id']}/production.json"))
        stage = packet["shots"][0]["stage_plan"]
        assert stage == new["payload"]["document"]["shots"][0]["stage_plan"]
        assert stage["cast"] == {"primary": body["character"], "secondary": body["second_character"]}
        assert stage["yaw_deg"] == 45 and stage["units"] == "m"
        assert "Bookshelf (2, -1)" in packet["shots"][0]["prompt"]
        assert all("stage_plan" not in shot for shot in packet["shots"][1:])
        assert ok(api.get(doc + "?version=1")) == old
        # A later edit cannot move the camera in this entry's production packet.
        body["shots"][0]["stage"]["camera"]["z"] = 2
        ok(api.put(f"{root}/plans/{sheet}?expected=2", headers=UI, json=body))
        assert ok(api.get(api_daily("gaming") + f"/entries/{entry['id']}/production.json")) == packet


def test_ten_accounts_batch_pins_distinct_cast_cards_topics_and_survives_restart(env):
    with TestClient(create_app(env.settings)) as api:
        ids = {}
        for slug in env.accounts:
            key, sheet = creative(api, slug)
            ids[slug] = (key, sheet)
            assert configure(api, slug, sheet)["plan_version"] == 1
        accounts = [{"slug": slug, "expected_version": 1} for slug in env.accounts]
        failed = api.post("/api/social/daily/prepare", headers=UI,
                          json={"day": str(DAY), "accounts": [*accounts[:-1], {**accounts[-1], "expected_version": 2}]})
        assert failed.status_code == 409
        with env.engine.connect() as conn:
            assert conn.scalar(select(func.count()).select_from(entries)) == 0
        rows = ok(api.post("/api/social/daily/prepare", headers=UI, json={"day": str(DAY), "accounts": accounts}))["entries"]
        assert len(rows) == len({r["brief"]["key"] for r in rows}) == 10
        for row in rows:
            slug = row["slug"]
            assert (row["brief"]["cast"][0]["id"], row["plan_id"]) == ids[slug]
            assert row["day"] == str(DAY) and row["plan_version"] == row["brief"]["cast"][0]["version"] == 1
            assert set(row["brief"]["cards"]) >= {"camera.dolly_in", "light.soft_window", "style.natural_documentary"}
            assert [(s["start_s"], s["end_s"]) for s in row["brief"]["shots"]] == [(0,5), (5,10), (10,15)]
            assert row["stage"] == "PLANNED" and row["master"] is None
            assert len(ok(api.get(api_daily(slug)))["entries"]) == 1
        row = next(r for r in rows if r["slug"] == "gaming")
        assert api.get(api_daily("food") + f"/entries/{row['id']}/preview.mp4").status_code == 404
        key, _ = ids["gaming"]
        ok(api.put(f"/api/accounts/gaming/creative-library/characters/{key}?expected=1", headers=UI,
                   json={"name": "Revised cast", "person": "fictional", "traits": {}}))
        other = prepare(api, "gaming", DAY + timedelta(days=1))
        assert other["scenario"] != row["scenario"] and other["character_name"] == "Cast gaming"
    fresh = make_engine(env.settings.db_url)
    try:
        stored, = daily.get_daily(fresh, "food")["entries"]
        assert stored["id"] == next(r["id"] for r in rows if r["slug"] == "food")
        with fresh.connect() as conn:
            assert conn.scalar(select(func.count()).select_from(Job).where(Job.stage == daily.TICK)) == 10
            assert conn.scalar(select(func.count()).select_from(Job).where(Job.stage == "s3.social.mock")) == 0
    finally:
        fresh.dispose()


def test_concurrent_preparation_replays_only_same_profile_and_day(env):
    with TestClient(create_app(env.settings)) as api:
        _, sheet = creative(api, "gaming")
        configure(api, "gaming", sheet)
        args = [{"slug": "gaming", "expected_version": 1}]
        with ThreadPoolExecutor(max_workers=5) as pool:
            receipts = list(pool.map(lambda _: daily.prepare(env.engine, DAY, args)[0]["id"], range(10)))
        assert len(set(receipts)) == 1
        assert configure(api, "gaming", sheet, expected_version=1, local_time="14:15")["version"] == 2
        refused = api.post(api_daily("gaming") + "/prepare", headers=UI, json={"day": str(DAY), "expected_version": 2})
        assert refused.json()["detail"]["code"] == "DAILY_DAY_ALREADY_PINNED"
        assert len(daily.get_daily(env.engine, "gaming")["entries"]) == 1
        assert configure(api, "gaming", sheet, expected_version=2, enabled=False)["tick_job_id"] is None
        assert api.post(api_daily("gaming") + "/prepare", headers=UI,
                        json={"day": str(DAY + timedelta(days=1)), "expected_version": 3}).status_code == 409


def test_automatic_tick_queues_one_preview_and_next_day_in_existing_cpu_queue(env, monkeypatch):
    with TestClient(create_app(env.settings)) as api:
        _, sheet = creative(api, "gaming")
        cfg = configure(api, "gaming", sheet)
    queue = JobQueue(env.engine)
    with env.engine.connect() as conn:
        due = conn.scalar(select(Job.next_attempt_at).where(Job.id == cfg["tick_job_id"]))
    monkeypatch.setattr(daily, "utcnow", lambda: due)
    lease = queue.lease("test-daily", ResourceClass.CPU, now=due, job_id=cfg["tick_job_id"])
    queue.start(lease, now=due)
    ctx = SimpleNamespace(check_cancelled=lambda: None, engine=env.engine, lease=lease)
    result = daily.tick(ctx)
    assert "entry_id" in result and "preview_job_id" in result
    assert daily.tick(ctx) == {"outcome": "PROFILE_CHANGED"}
    queue.complete(lease, result, now=due)
    with env.engine.connect() as conn:
        next_job = conn.scalar(select(profiles.c.tick_job_id).where(profiles.c.account_id == env.account))
        assert next_job != cfg["tick_job_id"] and conn.scalar(select(Job.next_attempt_at).where(Job.id == next_job)) > due
        assert conn.scalar(select(func.count()).select_from(entries)) == 1
        assert conn.scalar(select(func.count()).select_from(Job).where(Job.stage == daily.PREVIEW)) == 1


def test_stopped_planner_rearmed_only_by_operator_on_current_profile(env):
    with TestClient(create_app(env.settings)) as api:
        _, sheet = creative(api, "gaming")
        original = configure(api, "gaming", sheet)
        JobQueue(env.engine).cancel(original["tick_job_id"])
        # Replaying the original save after a lost response does not undo the stop.
        assert configure(api, "gaming", sheet) == original
        updated = configure(api, "gaming", sheet, expected_version=1)
        assert updated["version"] == 2 and updated["tick_job_id"] != original["tick_job_id"]
        with env.engine.connect() as conn:
            assert conn.scalar(select(Job.state).where(Job.id == original["tick_job_id"])) == "CANCELLED"
            assert conn.scalar(select(Job.state).where(Job.id == updated["tick_job_id"])) == "QUEUED"


def test_synthetic_15s_preview_own_bytes_ingest_then_explicit_bind(env, tmp_path):
    settings = activation_settings(media_settings(env.settings), tmp_path / "activation")
    with TestClient(create_app(settings)) as api:
        _, sheet = creative(api, "gaming")
        configure(api, "gaming", sheet)
        row = prepare(api, "gaming")
        root = api_daily("gaming") + f"/entries/{row['id']}"
        job = ok(api.post(root + "/render", headers=UI, json={}))["job_id"]
        assert ok(api.post(root + "/render", headers=UI, json={}))["job_id"] == job
        assert Worker(settings, env.engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0
        current = ok(api.get(api_daily("gaming")))["entries"][0]
        assert current["stage"] == "PREVIEW_READY" and current["job_state"] == "COMPLETED"
        movie = api.get(root + "/preview.mp4")
        assert movie.status_code == 200 and movie.headers["content-type"] == "video/mp4"
        assert movie.content[4:8] == b"ftyp" and sha256(movie.content).hexdigest() == current["preview_sha256"]
        runs = "/api/accounts/gaming/pipeline-runs"
        upload = ok(api.post(runs + "/uploads", headers=UI, json={"name":"local-timing.mp4","size":len(movie.content)}))
        ok(api.put(runs + "/uploads/" + upload["upload_id"], headers={**UI, "Content-Type":"application/octet-stream"}, content=movie.content))
        started = ok(api.post(runs, headers={**UI,"Idempotency-Key":"daily-synthetic-test"},
                              json={"upload_id":upload["upload_id"], "rights":{"class":"OWN", "basis":"Original synthetic test file"}}))
        candidate, = ok(api.get(api_daily("gaming")))["entries"][0]["candidate_runs"]
        assert candidate["id"] == started["id"]
        linked = ok(api.post(root + "/bind-run", headers=UI, json={"run_id":started["id"]}))
        assert linked["stage"] == "IN_REVIEW" and linked["source_mode"] == "PREVIEW" and linked["master"] is None


def test_operator_master_handoff_requires_selected_source_current_review_and_owned_run(env):
    with TestClient(create_app(env.settings)) as api:
        receipt = str(uuid4())
        key, sheet = creative(api, "gaming", person="real", consent=receipt)
        configure(api, "gaming", sheet)
        row = prepare(api, "gaming")
        root = api_daily("gaming") + f"/entries/{row['id']}"
        existing = ok(api.get(api_daily("gaming")))["source_runs"][0]
        assert api.post(root + "/bind-run", headers=UI, json={"run_id":existing["id"]}).status_code == 409
        assert ok(api.post(root + "/bind-run", headers=UI, json={"run_id":existing["id"],
                              "confirmed_source_sha256":existing["source_sha256"]}))["source_mode"] == "OPERATOR"
        target = destination(env)
        with pytest.raises(ReviewError) as waiting:
            schedule(env, body(env, target))
        assert waiting.value.code == "DAILY_MASTER_HANDOFF_REQUIRED"
        assert api.post(root + "/bind-master", headers=UI, json={**env.master,"sha256":"a"*64}).status_code == 409
        linked = ok(api.post(root + "/bind-master", headers=UI, json=env.master))
        assert linked["master"] == env.master and linked["stage"] == "MASTER_BOUND"
        with env.engine.connect() as conn:
            assert conn.scalar(select(func.count()).select_from(Job).where(Job.stage == "s3.social.mock")) == 0
        # Operator separately chooses a grant, text and time; the daily handoff never submits anything.
        job, = schedule(env, body(env, target))
        ok(api.put(f"/api/accounts/gaming/creative-library/consents/{receipt}?expected=1", headers=UI,
                   json={"subject":key,"status":"REVOKED","evidence":"Withdrawn before dispatch"}))
        refused = run_job(env, job, adapter=lambda *_a, **_kw: pytest.fail("Consent revoked before transmission"))
        assert refused["state"] in ("FAILED", "DEAD_LETTER") and refused["post_id"] is None
        with pytest.raises(ReviewError) as revoked:
            schedule(env, body(env, destination(env, "2")))
        assert revoked.value.code == "LOCAL_CONSENT_REQUIRED"
        ok(api.put(f"/api/accounts/gaming/creative-library/consents/{receipt}?expected=2", headers=UI,
                   json={"subject":key,"status":"ACTIVE","evidence":"New local planning permission"}))
        allowed, = schedule(env, body(env, destination(env, "3")))
        assert run_job(env, allowed)["post_id"].startswith("mock:X:")
        # An actual Review Undo and new approval changes decision identity even on identical master bytes.
        item = env.master["item_id"]
        for action in ("CLEARED", "APPROVED"):
            with env.engine.connect() as conn:
                version = conn.scalar(select(ContentItem.version).where(ContentItem.id == item))
            review(env.engine, env.paths, env.account, item, decision=action, expected_item_version=version,
                   edit_version_id=env.master["edit_id"],
                   subject_artifact_id=env.master["artifact_id"] if action == "APPROVED" else None)
        with env.engine.connect() as conn:
            decision = conn.scalar(select(ContentItem.current_review_decision_id).where(ContentItem.id == item))
        current = {**env.master, "decision_id": decision}
        assert current != env.master
        missed = api.post(root + "/bind-master", headers=UI, json=current)
        assert missed.json()["detail"]["code"] == "DAILY_MASTER_HANDOFF_CHANGED"
        swap = {**current, "expected_previous": env.master}
        assert ok(api.post(root + "/bind-master", headers=UI, json=swap))["master"] == current
        assert ok(api.post(root + "/bind-master", headers=UI, json=swap))["master"] == current
        flip(file_of(env, env.artifact))
        assert api.post(root + "/bind-master", headers=UI, json=current).json()["detail"]["code"] == "RENDER_UNAVAILABLE"
        assert api.post(api_daily("food") + f"/entries/{row['id']}/bind-run", headers=UI,
                        json={"run_id":existing["id"],"confirmed_source_sha256":existing["source_sha256"]}).status_code == 404


def test_live_local_consent_rechecked_on_cached_plan_and_worker_fencing(migrated):
    with TestClient(create_app(migrated)) as api:
        engine = api.app.state.engine
        with make_session_factory(engine).begin() as session:
            seed_from_files(session, migrated.configs_dir)
        receipt = str(uuid4())
        key, sheet = creative(api, "gaming", person="real", consent=receipt)
        configure(api, "gaming", sheet)
        row = prepare(api, "gaming")
        root = api_daily("gaming") + f"/entries/{row['id']}"
        job = ok(api.post(root + "/render", headers=UI, json={}))["job_id"]
        queue = JobQueue(engine)
        lease = queue.lease("fencing-test", ResourceClass.CPU, job_id=job)
        queue.start(lease)
        ctx = SimpleNamespace(lease=lease, engine=engine, settings=migrated, cancel=Event(), check_cancelled=lambda: None)

        class Interrupted:
            def render(self, *args):
                queue.cancel(job)
                return b"synthetic bytes from a stale worker"

        with pytest.raises(LeaseLost):
            daily.render(ctx, Interrupted())
        assert api.get(root + "/preview.mp4").status_code == 404
        assert ok(api.post(root + "/render", headers=UI, json={}))["job_state"] == "CANCELLED"
        again = {"previous_job_id": job}
        replacement = ok(api.post(root + "/render", headers=UI, json=again))
        assert replacement["job_id"] != job and replacement["job_state"] == "QUEUED"
        assert ok(api.post(root + "/render", headers=UI, json=again))["job_id"] == replacement["job_id"]
        ok(api.put(f"/api/accounts/gaming/creative-library/consents/{receipt}?expected=1", headers=UI,
                   json={"subject":key,"status":"REVOKED","evidence":"Owner withdrew consent"}))
        blocked = api.post(api_daily("gaming") + "/prepare", headers=UI,
                           json={"day":str(DAY + timedelta(days=1)), "expected_version":1})
        assert blocked.json()["detail"]["code"] == "LOCAL_CONSENT_REQUIRED"
        assert api.post(root + "/render", headers=UI, json={}).status_code == 422
        ok(api.put(f"/api/accounts/gaming/creative-library/consents/{receipt}?expected=2", headers=UI,
                   json={"subject":key,"status":"ACTIVE","expires_at":"2020-01-01T00:00:00Z",
                         "evidence":"Expired local consent"}))
        expired = api.post(root + "/render", headers=UI, json={})
        assert expired.json()["detail"]["code"] == "LOCAL_CONSENT_EXPIRED"


@pytest.mark.parametrize(("current", "at", "expected"), [
    ("2026-03-07T23:00:00+00:00", "02:30", "2026-03-09"),
    ("2026-10-31T23:00:00+00:00", "01:30", "2026-11-02"),
])
def test_recurring_tick_skips_nonexistent_and_repeated_wall_minutes(env, current, at, expected):
    profile = {"timezone": "America/New_York", "local_time": at, "version": 7}
    with write_transaction(env.engine) as conn:
        job_id = daily._next_tick(conn, env.account, profile, datetime.fromisoformat(current))
        payload = conn.scalar(select(Job.payload).where(Job.id == job_id))
        assert payload["day"] == expected


def test_daily_card_labels_keep_original_pins_and_never_modify_legacy_history(migrated):
    with TestClient(create_app(migrated)) as api:
        engine = api.app.state.engine
        with make_session_factory(engine).begin() as session:
            seed_from_files(session, migrated.configs_dir)
        _, sheet = creative(api, "gaming")
        configure(api, "gaming", sheet)
        row = prepare(api, "gaming")
        current = row["brief"]
        camera, light = "camera.dolly_in", "light.soft_window"
        name = current["cards"][camera]["name"]
        assert name["ru"] and name["en"] and name["ru"] != name["en"]
        old = {**current, "cards": {key: {k:v for k,v in pin.items() if k!="name"}
                                    for key,pin in current["cards"].items()}}
        assert daily._card_pin(old["cards"][camera]) == old["cards"][camera]
        old["cards"][light] = {**old["cards"][light], "sha256": "5"*64}
        with write_transaction(engine) as conn:
            conn.execute(entries.update().where(entries.c.id==row["id"]).values(brief=old))
        displayed, = ok(api.get(api_daily("gaming")))["entries"]
        assert displayed["brief"]["cards"][camera] == {**old["cards"][camera], "name": name}
        assert displayed["brief"]["cards"][light] == old["cards"][light]
        assert displayed["plan_sha256"] == row["plan_sha256"]
        with engine.connect() as conn:
            assert conn.scalar(select(entries.c.brief).where(entries.c.id==row["id"])) == old


def test_agent_assignment_is_pinned_idempotent_and_does_not_schedule(env):
    with TestClient(create_app(env.settings)) as api:
        actor, sheet = creative(api, "gaming")
        root = api_daily("gaming")
        before = ok(api.get(root))
        doc = "/api/accounts/gaming/creative-library/documents/plan/" + sheet
        rev = ok(api.get(doc + "?version=1"))
        body = dict(day=str(DAY), plan_id=sheet, plan_version=1, plan_sha256=rev["payload"]["sha256"],
                    timezone=before["timezone"], confirmed=True)

        def post(**changes):
            return api.post(root + "/assignment", headers=UI, json={**body, **changes})

        assert post(confirmed=False).status_code == 422
        assert post(plan_sha256="a" * 64).status_code == 409
        assert post(timezone="other").status_code == 409
        assert api.post(api_daily("food") + "/assignment", headers=UI, json=body).status_code == 404
        assert not ok(api.get(root))["entries"]
        with ThreadPoolExecutor(2) as pool:
            left, right = [ok(result) for result in pool.map(lambda _: post(), range(2))]
        assert left["id"] == right["id"] and left["job_id"] is None
        after = ok(api.get(root))
        assert not after["profile"] and len(after["entries"]) == 1
        assert after["entries"][0]["plan_sha256"] == body["plan_sha256"]
        new = ok(api.put("/api/accounts/gaming/creative-library/plans/" + sheet + "?expected=1",
                         headers=UI, json=plan(actor)))
        assert post(plan_version=2, plan_sha256=new["payload"]["sha256"]).status_code == 409
        assert ok(post())["id"] == left["id"]
        profile = configure(api, "gaming", sheet, enabled=False)
        assert post(day=str(DAY + timedelta(days=1))).status_code == 409
        assert ok(api.get(root))["profile"] == profile
