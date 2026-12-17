from tests.loopback_client import TestClient
from sqlalchemy import update

from factory.backend.api.app import create_app
from factory.backend.database.base import write_transaction
from factory.backend.database.models import PipelineRun
from factory.backend.pipeline.select import selection_snapshot
from factory.backend.selection.config import load_selection_config
from selection_helpers import config_with
from test_social_daily import UI, api_daily, configure, creative, ok, prepare
from test_pipeline_ingest import app_settings, engine, finalize, staged_upload


def test_daily_reports_the_bound_run_and_its_verified_selection_profile(app_settings, engine):
    with TestClient(create_app(app_settings)) as api:
        root = api_daily("gaming")
        _, plan = creative(api, "gaming")
        configure(api, "gaming", plan)
        entry = prepare(api, "gaming")
        assert entry["run_result"] is None
        started = ok(finalize(api, staged_upload(api)))
        current = ok(api.get(root))
        assert current["current_clip_min_ms"] == load_selection_config(app_settings.configs_dir / "selection.toml").duration.min_ms
        source = current["source_runs"][0]
        assert source["id"] == started["id"]
        bound = ok(api.post(f"{root}/entries/{entry['id']}/bind-run", headers=UI, json={
            "run_id": source["id"], "confirmed_source_sha256": source["source_sha256"]}))
        assert bound["run_result"]["id"] == source["id"]
        frozen = selection_snapshot(config_with(duration={"min_ms": 12_000}))
        query = update(PipelineRun).where(PipelineRun.id == source["id"])
        with write_transaction(engine) as conn:
            conn.execute(query.values(state="FAILED", outcome_code="NO_ELIGIBLE_CANDIDATES", current_job_id=None,
                                      config_snapshot={"selection": frozen}))
        found = ok(api.get(root))["entries"][0]["run_result"]
        assert found == {"id": source["id"], "state": "FAILED", "outcome_code": "NO_ELIGIBLE_CANDIDATES", "clip_min_ms": 12_000}
        with write_transaction(engine) as conn:
            conn.execute(query.values(config_snapshot={"selection": {**frozen, "sha256": "0" * 64}}))
        assert ok(api.get(root))["entries"][0]["run_result"] == {**found, "clip_min_ms": None}
        assert all(e["run_id"] != source["id"] for e in ok(api.get(api_daily("food")))["entries"])
