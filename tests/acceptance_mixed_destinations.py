"""An explicit mixed-destination trial against the existing mock journal and one owned test master."""
from collections import Counter
import json

import pytest

from factory.backend.database.base import make_engine
from factory.backend.review.service import ReviewError
from factory.backend.services import social_hub as hub, social_providers as providers
from test_social_hub import actor_overview, baseline, body, destination, env, run_job, schedule


def test_partial_mock_batch_reopen_and_reconcile(env):
    assert actor_overview(env)["mode"] == "MOCK"
    targets = [destination(env, "8001"), destination(env, "8002")]
    targets += [destination(env, platform=k) for k in ("INSTAGRAM", "TIKTOK", "YOUTUBE", "THREADS", "BLUESKY")]
    outcomes = ("ok", "cancel", "expired", "rate_limited", "timeout", "ok", "revoke")
    request = body(env, *targets)
    for index, (candidate, spec) in enumerate(zip(targets, request["targets"], strict=True)):
        spec["text"] = f'{candidate["platform"]} / Local test {index}'
    jobs = schedule(env, request)
    assert len(set(jobs)) == 7 and schedule(env, request) == jobs
    unknown = jobs[4]
    cancelled = hub.cancel(env.engine, env.account, jobs[1])
    assert cancelled["state"] == "CANCELLED"
    hub.revoke(env.engine, env.account, targets[-1]["id"], targets[-1]["version"])
    expected = {d["id"]: result for d, result in zip(targets, outcomes, strict=True)}
    calls = Counter()

    def simulate(platform, *, package, media):
        key = package["connection_id"]
        calls[key] += 1
        assert package["mode"] == "MOCK" and package["account_id"] == env.account
        assert package["sha256"] == env.master["sha256"]
        assert expected[key] not in ("cancel", "revoke")
        return providers.simulate(platform, package=package, media=media, outcome=expected[key])

    for job in reversed(jobs):
        run_job(env, job, simulate)
    results = {r["id"]: r for r in actor_overview(env)["jobs"]}
    states = ["COMPLETED", "CANCELLED", "FAILED", "FAILED", "PUBLISH_STATUS_UNKNOWN", "COMPLETED", "FAILED"]
    assert [results[k]["state"] for k in jobs] == states, [(r["state"], r["error"]) for r in results.values()]
    assert results[jobs[2]]["error"] == "MOCK_TOKEN_EXPIRED"
    assert results[jobs[3]]["error"] == "MOCK_RATE_LIMITED"
    for job, spec, target in zip(jobs, request["targets"], targets, strict=True):
        report = results[job]
        assert report["mode"] == "MOCK" and report["connection_id"] == target["id"]
        assert report["text"] == spec["text"] and report["cost_usd"] == "0"
        assert report["master"] == {k: env.master[k] for k in ("edit_id", "artifact_id", "sha256")}
        if report["state"] == "COMPLETED":
            assert report["post_id"].startswith(f'mock:{target["platform"]}:')
        else:
            assert report["post_id"] is None
    other = make_engine(env.settings.db_url)
    try:
        assert not hub.overview(other, env.accounts["food"], "UTC")["jobs"]
        assert hub.schedule(other, env.paths, env.account, request, request["timezone"])["jobs"] == jobs
        for job in jobs:
            restored = hub.run_now(other, env.paths, env.account, job, adapter=simulate)
            assert restored == results[job]
        with pytest.raises(ReviewError):
            hub.schedule(other, env.paths, env.account, body(env, targets[4]), env.timezone)
        assert hub.run_now(other, env.paths, env.account, unknown, adapter=simulate)["post_id"] is None
    finally:
        other.dispose()
    assert calls == Counter({k: 1 for k, v in expected.items() if v not in ("cancel", "revoke")})
    # Explicit new request only for a definite failure after rate recovery.
    replacement, = schedule(env, body(env, targets[3]))
    assert replacement not in jobs
    expected[targets[3]["id"]] = "ok"
    retried = run_job(env, replacement, simulate)
    assert retried["state"] == "COMPLETED" and retried["post_id"].startswith("mock:TIKTOK:")
    saved = {r["id"]: r for r in actor_overview(env)["jobs"]}
    assert len(saved) == 8 and all(saved[job] == results[job] for job in jobs)
    assert sum(calls.values()) == 6 and calls[targets[4]["id"]] == 1
    print(json.dumps({"mode": "MOCK", "master": env.master, "timezone": env.timezone,
                      "states_before_retry": dict(Counter(states)), "adapter_calls": sum(calls.values()),
                      "billing_external_usd": 0, "observed_views": None, "clicks": None, "revenue": None,
                      "jobs": [{k: row[k] for k in ("id", "platform", "state", "error", "manifest_sha256",
                                "events", "post_id")} for row in [results[j] for j in jobs] + [retried]]}))
