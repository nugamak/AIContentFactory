"""Explicit #320/#325 fixture follow-up. Operates only on a test DB and one owned generated clip."""
from hashlib import sha256
import json
from types import SimpleNamespace

import pytest

from factory.backend.api.app import create_app
from factory.backend.core.ids import utcnow
from factory.backend.database.base import make_session_factory
from factory.backend.database.models import Artifact, ContentItem, PipelineRun
from factory.backend.pipeline.storage import MediaPaths
from factory.backend.review.service import ReviewError
from factory.backend.services.config_service import resolve_for_account
from test_creative_library import TestClient, UI
from test_s2_approval import approve, decisions_of
from test_social_hub import actor_overview, body, destination, run_job, schedule
from tests.test_discovery import disc, rows

recipe = pytest.importorskip("acceptance_discovery_recipe")


def transfer(settings, engine, account, tmp_path):
    assert settings.data_dir.resolve() == (tmp_path / "data").resolve()
    pipeline, = rows(engine, PipelineRun)
    source, = rows(engine, Artifact, Artifact.id == pipeline["source_artifact_id"])
    item, = rows(engine, ContentItem)
    assert source["account_id"] == item["account_id"] == account
    assert source["producer"]["external_id"] == "fxVideo0001" and source["producer"]["use"] == "CLIP_ONLY"
    assert source["rights_attested_by"] == "policy:permitted-original"
    assert source["rights_class"] == "OWN" and item["current_review_decision_id"] is None
    with make_session_factory(engine)() as session:
        zone = resolve_for_account(session, "gaming")[1].config.account.timezone
    env = SimpleNamespace(account=account, engine=engine, timezone=zone, paths=MediaPaths(settings.media_dir))
    assert actor_overview(env)["mode"] == "MOCK" and not actor_overview(env)["jobs"]
    with TestClient(create_app(settings)) as api:
        path = "/api/accounts/gaming/content-items/" + item["id"]
        ready = api.get(path + "/approval-render").json()["approval_render"]
        assert ready["state"] == "READY" and ready["edit_version_id"] == item["current_edit_version_id"]
        media = api.get(path + "/approval-renders/" + ready["artifact_id"])
        assert media.is_success and media.content == (tmp_path / "review.mp4").read_bytes()
        digest = sha256(media.content).hexdigest()
        # This is solely a simulated decision on the generated fixture in the test's own disposable DB.
        approve(env, item, ready["edit_version_id"], ready["artifact_id"])
        decision, = decisions_of(env, item["id"])
        env.master = dict(item_id=item["id"], edit_id=ready["edit_version_id"], artifact_id=ready["artifact_id"],
                          decision_id=decision["id"], sha256=digest, rights_version=source["rights_version"])
        env.now = utcnow()
        plan = body(env, destination(env))
        with pytest.raises(ReviewError) as missing:
            schedule(env, plan)
        assert missing.value.code == "RIGHTS_UNKNOWN" and not actor_overview(env)["jobs"]
        route = "/api/accounts/gaming/source-artifacts/" + source["id"] + "/rights"
        grant = dict(rights_class="OWN", basis="Owned local test pattern. Mock delivery only.",
                     expected_rights_version=source["rights_version"])
        assert api.put(route.replace("/gaming/", "/food/"), headers=UI, json=grant).status_code == 404
        update = api.put(route, headers=UI, json=grant)
        assert update.status_code == 200, update.text
        version = update.json()["version"]
        assert version == source["rights_version"] + 1
        with pytest.raises(ReviewError) as stale:
            schedule(env, plan)
        assert stale.value.code == "SOCIAL_APPROVAL_OR_RIGHTS_CHANGED"
        plan["master"]["rights_version"] = version
        job, = schedule(env, plan)
        result = run_job(env, job)
        assert result["state"] == "COMPLETED" and result["post_id"].startswith("mock:X:")
        assert schedule(env, plan) == [job] and len(actor_overview(env)["jobs"]) == 1
        receipt = {"fixture_only": True, "source": source["sha256"], "master": plan["master"],
                   "before": [missing.value.code, stale.value.code], "job": job, "receipt": result["post_id"]}
        (tmp_path / "delivery.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
        print(digest, job, result["post_id"])


def test_discovery_mock_only(disc, tmp_path, monkeypatch):
    recipe.test_permitted_short(disc, tmp_path, monkeypatch)
    settings, engine, gaming, _ = disc
    transfer(settings, engine, gaming.id, tmp_path)
