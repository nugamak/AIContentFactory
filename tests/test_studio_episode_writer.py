"""Changing the available writer between saving and starting must not consume a day."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from factory.backend.database.models import Job
from factory.backend.services import studio_episode
from test_creative_library import UI, studio  # noqa: F401
from test_social_daily import ok
from test_studio_episode import API, draft, start


@pytest.mark.parametrize("route", ["run", "schedule"])
def test_writer_pin_before_first_assignment(studio, monkeypatch, route):
    api, db = studio
    graph = draft(api)
    saved = ok(api.post(API, headers=UI, json=graph))
    daily = studio_episode.daily
    due = daily.scheduled_utc(f"{saved['day']}T10:10", saved["timezone"])
    monkeypatch.setattr(daily, "utcnow", lambda: due - timedelta(minutes=5))
    monkeypatch.setattr(studio_episode, "_local", lambda s, v: object.__setattr__(s, "desktop_cycle_sha", "a" * 64))
    monkeypatch.setattr(studio_episode.local_script, "MODEL_SHA", "b" * 64)

    def launch(version):
        body = start(version)
        if route == "schedule":
            body["local_time"] = "10:10"
        return api.post(f"{API}/{route}", headers=UI, json=body)

    stale = launch(saved)
    assert stale.status_code == 409 and stale.json()["detail"]["code"] == "DAILY_GRAPH_STALE"
    with db.connect() as conn:
        assert not conn.scalar(select(daily.entries.c.id))
        assert not conn.scalar(select(Job.id))

    # Re-save with the current writer. Both a new launch and its replay must remain usable.
    graph["expected_version"] = 1
    graph["graph"]["revision"] = 2
    current = ok(api.post(API, headers=UI, json=graph))
    accepted = ok(launch(current))
    db.dispose()
    assert ok(launch(current)) == accepted
    trace = ok(api.get(API + "/run", params=start(current)["pin"]))
    assert trace["job_id"] == accepted["job_id"] and trace["entry_id"] == accepted["entry_id"]
    assert trace["state"] == "QUEUED" and not trace["children"]
    with db.connect() as conn:
        assert conn.execute(select(daily.entries.c.id)).scalar_one() == accepted["entry_id"]
        assert conn.execute(select(Job.id)).scalar_one() == accepted["job_id"]
