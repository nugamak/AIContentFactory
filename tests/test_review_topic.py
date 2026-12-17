"""Only the original, declared local import may carry its search topic into Review."""
from sqlalchemy import update
from test_pipeline_ingest import app_settings, client, engine, finalize, rows, staged_upload

from factory.backend.core.ids import utcnow
from factory.backend.database.models import Artifact, Job, PipelineRun


def test_same_video_in_two_accounts_and_deliberate_reprocessing(client, engine):
    url = "https://youtu.be/Ab3_567-901"
    original = finalize(client, staged_upload(client), youtube_url=url, youtube_topic="Новая тема").json()
    other = finalize(client, staged_upload(client, slug="food"), slug="food",
                     youtube_url=url, youtube_topic="Separate topic").json()
    repeat = finalize(client, staged_upload(client),
                      rights={"confirm_current": True, "expected_rights_version": 1}).json()
    assert original["source_artifact_id"] == repeat["source_artifact_id"]
    # Read-model fixture. No worker or clip quality claims.
    with engine.begin() as conn:
        conn.execute(update(PipelineRun).values(state="COMPLETED", stage="QUALITY_CHECKS", finished_at=utcnow()))
    base = "/api/accounts/{}/pipeline-runs/{}/review"
    assert client.get(base.format("gaming", original["id"])).json()["local_topic"] == "Новая тема"
    assert client.get(base.format("food", original["id"])).status_code == 404
    assert client.get(base.format("food", other["id"])).json()["local_topic"] == "Separate topic"
    gaming = client.get("/api/accounts/gaming/review/inbox").json()["runs"]
    assert {r["id"]: r.get("local_topic") for r in gaming} == {original["id"]: "Новая тема", repeat["id"]: None}
    assert "local_topic" not in client.get(base.format("gaming", repeat["id"])).json()
    # Corrupt producer metadata cannot cause a cross-account lookup.
    foreign, = rows(engine, Artifact, Artifact.id == other["source_artifact_id"])
    with engine.begin() as conn:
        conn.execute(update(Artifact).where(Artifact.id == original["source_artifact_id"])
                     .values(producer=foreign["producer"]))
    assert "local_topic" not in client.get(base.format("gaming", original["id"])).json()
    assert len(rows(engine, Job)) == 3
