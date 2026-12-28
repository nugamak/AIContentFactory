"""Account-scoped server and model selection on the offline Studio worker."""
import re
import socket

import httpx
import pytest
from sqlalchemy import select

from factory.backend.database.models import AICall, Job
from factory.backend.services import studio_muse
from test_studio_muse import ROOT, UI, execute, ok, studio
from test_studio_muse_source import finish

FOOD = ROOT.replace("gaming", "food")
ORIGIN = "https://video.example.invalid"
PROFILE = {"origin": ORIGIN, "model": "demo/video-v1"}


@pytest.fixture(autouse=True)
def offline_only(monkeypatch, memory_keyring):
    def forbidden(*args, **kwargs):
        pytest.fail("Offline Studio attempted network or credential access")

    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", forbidden)
    for method in ("get_password", "set_password", "delete_password"):
        monkeypatch.setattr(memory_keyring, method, forbidden)


def register(api, root=ROOT, **changes):
    profile = PROFILE | changes
    result = ok(api.post(root + "/server", headers=UI, json=profile))
    server = result["server"]
    assert re.fullmatch(r"[a-f0-9]{36}", server["id"])
    assert server == dict(profile, id=server["id"], mode="MOCK")
    assert result["account_id"] == ok(api.get(root))["account_id"]
    return server


def save(api, server, scenario="normal"):
    data = {"prompt": "Same shot", "scenario": scenario, "server_id": server["id"]}
    plan = ok(api.post(ROOT, headers=UI, json=data))
    url = ROOT + "/" + plan["id"]
    assert ok(api.get(url))["server"] == server
    return url, {"sha256": plan["sha256"], "confirmed": True}


def test_server_rejects_credentials_and_invalid_profiles(studio):
    api, db = studio
    for origin in (
        "http://video.example.invalid", "https://user:canary@video.example.invalid",
        ORIGIN + "/v1/videos", ORIGIN + "?key=canary", ORIGIN + "#canary",
        ORIGIN + ":0", ORIGIN + ":65536", ORIGIN + ":abc", "https://127.0x1", "https://127.0.0.0x01",
    ):
        response = api.post(ROOT + "/server", headers=UI, json=dict(PROFILE, origin=origin))
        assert response.status_code == 422 and "canary" not in response.text, origin
    for model in ("", "a" * 129, "two words", "../video", "demo/../video", "demo\\video"):
        response = api.post(ROOT + "/server", headers=UI, json=dict(PROFILE, model=model))
        assert response.status_code == 422, model
    for extra in ({"api_key": "canary"}, {"mode": "LIVE"}):
        response = api.post(ROOT + "/server", headers=UI, json=PROFILE | extra)
        assert response.status_code == 422 and "canary" not in response.text
    assert not ok(api.get(ROOT))["servers"]
    with db.connect() as conn:
        assert conn.scalar(select(AICall.id)) is None


def test_server_plans_pin_account_origin_and_model(studio):
    api, db = studio
    first = register(api)
    assert register(api) == first
    assert ok(api.get(ROOT))["servers"] == [first]
    assert ok(api.get(FOOD))["servers"] == []
    foreign = register(api, FOOD)
    assert foreign["id"] != first["id"]
    data = {"prompt": "Same shot", "scenario": "normal"}
    assert api.post(FOOD, headers=UI, json=dict(data, server_id=first["id"])).status_code == 404
    assert api.post(ROOT, headers=UI, json=data).status_code == 409
    a, pin = save(api, first)
    other_model = register(api, model="demo/video-v2")
    other_origin = register(api, origin=ORIGIN + ":8443")
    b, second = save(api, other_model)
    c, third = save(api, other_origin)
    assert len({a, b, c}) == len({pin["sha256"], second["sha256"], third["sha256"]}) == 3
    db.dispose()
    history = ok(api.get(ROOT))
    assert not history["connected"]
    assert {row["id"]: row["server_id"] for row in history["plans"]} == {
        url.rsplit("/", 1)[1]: profile["id"]
        for url, profile in ((a, first), (b, other_model), (c, other_origin))
    }
    assert save(api, first) == (a, pin)
    assert api.get(a.replace("gaming", "food")).status_code == 404
    assert api.post(a.replace("gaming", "food") + "/run", headers=UI, json=pin).status_code == 404
    assert api.post(a + "/run", headers=UI, json=second).status_code == 409
    assert not ok(api.get(FOOD))["plans"]
    with db.connect() as conn:
        assert conn.scalar(select(Job.id)) is None


def test_server_restart_keeps_one_operation_and_exact_review(studio, migrated, monkeypatch):
    api, db = studio
    server = register(api)
    url, pin = save(api, server, "restart")
    job = ok(api.post(url + "/run", headers=UI, json=pin))["job_id"]
    monkeypatch.setattr(studio_muse, "_session", lambda: "first")
    execute(migrated, db, job)
    waiting = ok(api.get(url))
    assert waiting["phase"] == "WAIT_RESTART" and waiting["operation_id"]
    assert waiting["counts"] == dict(create=1, status=0, content=0)
    register(api, model="demo/video-v2")
    db.dispose()
    monkeypatch.setattr(studio_muse, "_session", lambda: "second")
    assert ok(api.post(url + "/run", headers=UI, json=pin))["job_id"] == job
    execute(migrated, db, job)
    ready = finish(api, db, migrated, url, job)
    assert ready["job_id"] == job and ready["operation_id"] == waiting["operation_id"]
    assert ready["server"] == server and ready["state"] == "COMPLETED"
    item = ready["review"]["item_id"]
    assert ok(api.get(f"/api/accounts/gaming/content-items/{item}/edit"))["offline_test"] is True
    with db.connect() as conn:
        assert conn.scalar(select(Job.stage).where(Job.id == job)) == "creative.studio.muse_mock"
        call = conn.execute(select(AICall.__table__).where(AICall.job_id == job)).one()
        assert (call.provider, call.model) == ("server-video-mock", server["model"])
        assert call.account_id == ready["account_id"] and call.output_sha256 == ready["source_sha256"]
        assert call.actual_cost_micros == call.estimated_cost_micros == 0
    assert ok(api.post(url + "/run", headers=UI, json=pin))["job_id"] == job
    assert ok(api.get(url)) == ready


def test_server_lost_ack_blocks_new_create_and_queue_retry(studio, migrated):
    api, db = studio
    server = register(api)
    url, pin = save(api, server, "lost")
    job = ok(api.post(url + "/run", headers=UI, json=pin))["job_id"]
    execute(migrated, db, job)
    db.dispose()
    stopped = ok(api.get(url))
    assert stopped["phase"] == "OUTCOME_UNKNOWN" and stopped["state"] == "FAILED"
    assert stopped["counts"] == dict(create=1, status=0, content=0)
    assert not any(stopped[key] for key in ("operation_id", "review", "master", "recheck"))
    assert ok(api.post(url + "/run", headers=UI, json=pin))["job_id"] == job
    changed = {"server_id": server["id"], "prompt": " Same   shot ", "scenario": "normal"}
    assert api.post(ROOT, headers=UI, json=changed).status_code == 409
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    assert ok(api.get(url)) == stopped


def test_server_canonical_origin_and_profile_mutation_stop_dispatch(studio, migrated):
    from factory.backend.creative.models import CreativeVersion
    from factory.backend.database.base import write_transaction

    api, db = studio
    healthy = register(api, model="demo/other")
    ok(api.post(ROOT + "/connect", headers=UI))
    old = ok(api.post(ROOT, headers=UI, json={"prompt": "Muse test", "scenario": "normal"}))
    canonical = register(api)
    saved = ok(api.post(ROOT + "/server", headers=UI, json=dict(PROFILE, origin="HTTPS://Video.Example.Invalid:443/")))
    assert saved["server"] == canonical
    url, pin = save(api, canonical)
    job = ok(api.post(url + "/run", headers=UI, json=pin))["job_id"]
    with write_transaction(db) as conn:
        versions = CreativeVersion.__table__
        original = conn.scalar(select(versions.c.payload).where(versions.c.document_id == canonical["id"]))
        conn.execute(versions.update().where(versions.c.document_id == canonical["id"])
                     .values(payload=dict(original, model="different")))
    assert api.get(url).status_code == 409
    assert api.post(url + "/run", headers=UI, json=pin).status_code == 409
    history = ok(api.get(ROOT))
    assert history["servers"] == [healthy] and history["connected"]
    assert old["id"] in {plan["id"] for plan in history["plans"]}
    assert ok(api.get(ROOT + "/" + old["id"]))["prompt"] == "Muse test"
    execute(migrated, db, job)
    with db.connect() as conn:
        assert conn.scalar(select(Job.state).where(Job.id == job)) == "FAILED"
        assert conn.scalar(select(AICall.id)) is None


def test_server_wire_is_offline_and_binds_the_original_request(tmp_path):
    from factory.backend.core.ids import sha256_hex
    from factory.backend.creative.server_video import ServerVideo, profile
    from factory.backend.creative.replicate_result import ResultError

    server = profile(ORIGIN + ":8443", PROFILE["model"])
    key = "a" * 64
    operation = "video_123"
    valid = dict(id=operation, object="video", model=server["model"], status="completed",
                 seconds="15", size="720x1280", request_key=key)
    payload = b"fixture"
    headers = {"Content-Type": "video/mp4", "X-Request-Key": key, "X-Operation-ID": operation,
               "X-Content-SHA256": sha256_hex(payload)}
    response = valid.copy()
    content = headers.copy()
    seen = []

    def fixture(request):
        assert str(request.url).startswith(server["origin"] + "/v1/videos")
        assert "authorization" not in request.headers
        assert request.headers.get("idempotency-key") == (key if request.method == "POST" else None)
        seen.append((request.method, request.url.path))
        if request.url.path.endswith("/content"):
            return httpx.Response(200, content=payload, headers=content)
        return httpx.Response(200, json=response)

    with pytest.raises(TypeError):
        ServerVideo(server, object(), key)
    client = ServerVideo(server, httpx.MockTransport(fixture), key)
    inputs = client.inputs("sample", "9:16")
    with pytest.raises(ResultError, match="SERVER_REQUEST_INVALID"):
        client.create(inputs, "unwanted")
    assert not seen
    assert client.create(inputs, "") == operation
    for field in ("model", "request_key"):
        response = dict(valid, **{field: "different"})
        with pytest.raises(ResultError, match="MUSE_INVALID_ACK"):
            client.create(inputs, "")
        with pytest.raises(ResultError, match="MUSE_OPERATION_CHANGED"):
            client.receive(operation, inputs, sha256_hex("sample"), tmp_path / "out", None)
        assert seen[-1] == ("GET", "/v1/videos/video_123")
    response = valid.copy()
    for field in ("X-Request-Key", "X-Operation-ID", "X-Content-SHA256"):
        content = dict(headers, **{field: "wrong"})
        with pytest.raises(ResultError, match="SERVER_CONTENT_MISMATCH"):
            client.receive(operation, inputs, sha256_hex("sample"), tmp_path / "out", None)
    assert not list(tmp_path.iterdir())
