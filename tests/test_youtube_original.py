"""A local YouTube reference is an operator declaration, not provider metadata."""
from test_pipeline_ingest import account_id, app_settings, client, engine, finalize, paths, rows, staged_upload

from factory.backend.database.models import Artifact, DiscoveryEvent, DiscoveryProfile, DiscoveryRun, Job, PipelineRun, Source

ID = "Ab3_567-901"
WATCH = f"https://www.youtube.com/watch?v={ID}"


def test_local_match_is_idempotent_account_scoped_and_never_a_live_search(client, engine, app_settings):
    uid = staged_upload(client)
    first = finalize(client, uid, youtube_url=WATCH, youtube_topic="New topic")
    assert first.status_code == 201, first.text
    for url in (f"https://youtu.be/{ID}", f"https://youtube.com/shorts/{ID}"):
        replay = finalize(client, uid, youtube_url=url, youtube_topic="New topic")
        assert replay.json()["replayed"] and replay.json()["id"] == first.json()["id"]
    assert finalize(client, uid, youtube_url=WATCH, youtube_topic="Changed").status_code == 409
    assert finalize(client, staged_upload(client), youtube_url=WATCH).status_code == 409
    changed = staged_upload(client, data=b"different edition" * 800)
    conflict = finalize(client, changed, youtube_url=f"https://youtu.be/{ID}")
    assert conflict.status_code == 409 and conflict.json()["detail"]["code"] == "YOUTUBE_ORIGINAL_LINKED"
    assert conflict.json()["detail"]["original_run_id"] == first.json()["id"]
    assert not paths(app_settings).resolve_rel(account_id(engine, "gaming"), f"src/{changed}.mp4").exists()
    assert len(rows(engine, DiscoveryEvent)) == len(rows(engine, DiscoveryRun)) == 1
    assert len(rows(engine, Job)) == len(rows(engine, PipelineRun)) == len(rows(engine, Artifact)) == 1
    assert rows(engine, Job)[0]["stage"] == "s1.prepare"
    discovery, = rows(engine, DiscoveryRun)
    profile, = rows(engine, DiscoveryProfile)
    assert profile["status"] == "ARCHIVED" and profile["provider"] == "YOUTUBE"
    assert not discovery["job_id"] and discovery["data_origin"] == "LOCAL_IMPORT"
    detail = "/api/accounts/{}/discovery/runs/" + discovery["id"]
    assert client.get(detail.format("food")).status_code == 404
    body = client.get(detail.format("gaming")).json()
    assert body["run"]["local_pipeline_id"] == first.json()["id"]
    assert body["run"]["local_topic"] == "New topic"
    assert body["run"]["queries"] == [] and body["run"]["quota"] == {"search_calls": 0, "units": 0}
    item, = body["results"]["kept"]
    assert item["source"]["url"] == WATCH and item["metrics"] is None
    assert item["source"]["rights"]["status"] == "UNKNOWN"
    other = staged_upload(client, slug="food")
    second = finalize(client, other, slug="food", youtube_url=WATCH)
    assert second.status_code == 201
    another = staged_upload(client, slug="food", data=b"other encode" * 800)
    blocked = finalize(client, another, slug="food", youtube_url=WATCH)
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["original_run_id"] == second.json()["id"] != first.json()["id"]
    source, = rows(engine, Source)
    assert source["external_id"] == ID and source["metadata_state"] == "UNAVAILABLE"
    assert len(rows(engine, DiscoveryEvent)) == len(rows(engine, Job)) == 2
    for slug in ("gaming", "food"):
        account = account_id(engine, slug)
        a, = rows(engine, Artifact, Artifact.account_id == account)
        run, = rows(engine, DiscoveryRun, DiscoveryRun.account_id == account)
        assert a["producer"]["association"] == "OPERATOR_DECLARED"
        assert a["producer"]["source_id"] == source["id"]
        assert a["producer"]["discovery_run_id"] == run["id"]


def test_before_upload_only_the_same_account_can_recover_its_own_run(client, engine):
    path = "/api/accounts/{}/pipeline-runs/youtube-originals/" + ID
    absent = {"linked": False, "original_run_id": None}
    assert client.get(path.format("gaming")).json() == absent
    assert client.get(path.format("nobody")).status_code == 404
    assert client.get(path.format("gaming") + "x").status_code == 422
    assert not rows(engine, Source)
    first = finalize(client, staged_upload(client), youtube_url=WATCH)
    for _ in range(2):
        found = client.get(path.format("gaming"))
        assert found.headers["cache-control"] == "no-store"
        assert found.json() == {"linked": True, "original_run_id": first.json()["id"]}
        assert client.get(path.format("food")).json() == absent
    assert len(rows(engine, DiscoveryRun)) == len(rows(engine, Job)) == len(rows(engine, PipelineRun)) == 1


def test_invalid_or_unlicensed_links_create_nothing(client, engine):
    uid = staged_upload(client)
    for url in (ID, WATCH + "&key=example", WATCH + "&v=" + ID, WATCH + "#t=30", WATCH[:-1],
                WATCH.replace(".com", ".com.other"), WATCH.replace("www.", "user@"), "file:///test"):
        assert finalize(client, uid, youtube_url=url).status_code == 422
    assert finalize(client, uid, youtube_url=WATCH, instagram_url="https://instagram.com/p/ok/").status_code == 422
    assert finalize(client, uid, youtube_topic="no URL").status_code == 422
    assert finalize(client, uid, youtube_url=WATCH, rights={"class": "UNKNOWN"}).status_code == 422
    for model in (Source, DiscoveryProfile, DiscoveryEvent, Artifact, Job):
        assert not rows(engine, model)
