"""Explicit offline acceptance run. Renders ten account-owned 15-second masters."""
from tests.loopback_client import TestClient

from factory.backend.api.app import create_app
from factory.backend.jobs.states import ResourceClass
from factory.backend.services.social_providers import CATALOG
from factory.backend.workers.runner import Worker
from master_helpers import UI
from social_hub_helpers import make_social_master
from test_social_hub import baseline, body, env  # noqa: F401 - shared isolated fixtures


def test_ten_approved_masters_survive_batch_replay_and_dispatch(env, tmp_path, record_testsuite_property):
    plans = []
    masters = {}
    with TestClient(create_app(env.settings)) as api:
        for index, (slug, account_id) in enumerate(env.accounts.items(), start=1):
            root = f"/api/accounts/{slug}/social"
            if slug != "gaming":  # The baseline has already rendered and approved gaming.
                make_social_master(env.settings, env.engine, account_id, tmp_path / slug)
            overview = api.get(root).json()
            master, = overview["masters"]
            assert master["duration_us"] == 15_000_000 and master["rights_class"] == "OWN"
            masters[slug] = {key: master[key] for key in env.master}
            target = api.put(root + "/connections", headers=UI, json={
                "platform": "X", "external_id": str(index), "label": slug,
                "scopes": CATALOG["X"]["required_scopes"],
            })
            assert target.status_code == 200, target.text
            plan = body(env, target.json(), timezone=overview["timezone"])
            plan["master"] = masters[slug]
            plans.append({"slug": slug, "plan": plan})

        assert len({master["artifact_id"] for master in masters.values()}) == 10
        url = "/api/social/batches"
        preview = api.post(url + "/preview", headers=UI, json={"entries": plans})
        assert preview.status_code == 200, preview.text
        packet = {"entries": plans, "preview_sha256": preview.json()["preview_sha256"]}
        submitted = api.post(url, headers=UI, json=packet)
        assert submitted.status_code == 200, submitted.text
        scheduled = {row["slug"]: row["jobs"] for row in submitted.json()["entries"]}
        assert scheduled.keys() == masters.keys()
        assert all(len(jobs) == 1 for jobs in scheduled.values())
        assert len({jobs[0] for jobs in scheduled.values()}) == 10

    # The worker opens the real files and uses the existing offline PUB adapters.
    assert Worker(env.settings, env.engine, ResourceClass.PUB, max_jobs=10, idle_exit_s=0).run() == 0
    with TestClient(create_app(env.settings)) as restarted:
        replay = restarted.post(url, headers=UI, json=packet)
        assert replay.status_code == 200 and replay.json() == submitted.json()
        receipts = set()
        for slug, (job_id,) in scheduled.items():
            root = f"/api/accounts/{slug}/social"
            overview = restarted.get(root).json()
            job, = overview["jobs"]
            assert (job["id"], job["mode"], job["state"], job["cost_usd"]) == (job_id, "MOCK", "COMPLETED", "0")
            assert job["master"] == {key: masters[slug][key] for key in ("edit_id", "artifact_id", "sha256")}
            assert job["item_id"] == masters[slug]["item_id"]
            assert [event["kind"] for event in job["events"]] == ["SCHEDULED", "SUBMITTING", "CONFIRMED"]
            assert job["post_id"].startswith("mock:X:")
            receipts.add(job["post_id"])
            record_testsuite_property(f"{slug}.receipt", job["post_id"])
            record_testsuite_property(f"{slug}.manifest_sha256", job["manifest_sha256"])
            quota = next(p["mock_quota"] for p in overview["providers"] if p["platform"] == "X")
            assert (quota["used"], quota["remaining"]) == (1, quota["limit"] - 1)
            assert restarted.post(root + f"/jobs/{job_id}/simulate", headers=UI, json={}).json() == job
            other = "food" if slug == "gaming" else "gaming"
            assert restarted.post(f"/api/accounts/{other}/social/jobs/{job_id}/simulate",
                                  headers=UI, json={}).status_code == 404
        assert len(receipts) == 10
