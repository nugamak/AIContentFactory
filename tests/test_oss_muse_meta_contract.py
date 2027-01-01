"""Compare the published Meta JSON shape with the existing local Studio receiver.

No client ever sends an HTTP request to the projected host. Only the original
simulator can produce media in these tests.
"""
from dataclasses import replace
from hashlib import sha256
from importlib import import_module
import json

import httpx
import pytest
from sqlalchemy import select

from factory.backend.core.ids import hash_payload
from factory.backend.creative import muse
from factory.backend.database.models import AICall, AuditLog, Job
from factory.backend.services import studio_muse
from test_studio_muse import UI, execute, media_settings, ok, prepare, studio

meta = import_module("tools.oss-probes.muse_meta_contract")
INPUT = muse.inputs("sample", "9:16")
PIN = meta.Binding("account-a", "connection-a", 1, "project-a", "job-a", "a" * 64, hash_payload(INPUT))
URL = "https://muse.invalid/v1/videos"
OP = "video_example"


@pytest.fixture(autouse=True)
def forbid_live_http(monkeypatch):
    def blocked(*_args, **_kwargs):
        pytest.fail("The offline Meta contract must not use a network transport")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", blocked)


@pytest.mark.parametrize("change", [
    dict(account_id="b"), dict(connection_id="b"), dict(credential_revision=2), dict(project_id="b"),
    dict(job_id="b"), dict(version_sha256="b" * 64), dict(request_sha256="b" * 64),
    dict(safety_identifier="b" * 64),
])
def test_stale_context_cannot_project_either_read(change):
    for suffix in ("", "/content"):
        req = httpx.Request("GET", f"{URL}/{OP}{suffix}")
        with pytest.raises(muse.ResultError, match="META_BINDING_CHANGED"):
            meta.prepare(req, saved=PIN, current=replace(PIN, **change), operation_id=OP)


def test_only_the_pinned_text_recipe_is_quotable():
    assert meta.estimate(INPUT).public() == {"amount_micros": 1_200_000, "currency": "USD"}
    assert muse.MuseVideo.estimate.amount_micros == 0
    for extra in (dict(duration=15.0), dict(model="other"), dict(reference_videos=["external"]),
                  dict(safety_identifier="user@example.invalid"), dict(seconds="15")):
        with pytest.raises(muse.ResultError):
            meta.estimate(dict(INPUT, **extra))
    with pytest.raises(muse.ResultError):
        replace(PIN, safety_identifier="user@example.invalid")


def test_no_implicit_create_or_read_and_no_dynamic_origin():
    post = httpx.Request("POST", URL, json=INPUT)
    for req, op, submit in [
        (post, None, False), (post, OP, True), (httpx.Request("POST", URL, json=dict(INPUT, prompt="b")), None, True),
        (httpx.Request("GET", URL + "/" + OP), None, False),
        (httpx.Request("GET", URL + "/video_other/content"), OP, False),
        (httpx.Request("GET", URL + "/" + OP + "?extra=1"), OP, False),
        (httpx.Request("GET", "https://other.invalid/v1/videos/" + OP), OP, False),
    ]:
        with pytest.raises(muse.ResultError):
            meta.prepare(req, saved=PIN, current=PIN, operation_id=op, first_submit=submit)


def test_optional_pseudonym_and_synthetic_bearer_are_scoped():
    pin = replace(PIN, safety_identifier="c" * 64)
    req = httpx.Request("POST", URL, json=INPUT, headers={"Cookie": "unrelated"})
    sample = meta.prepare(req, saved=pin, current=pin, operation_id=None, first_submit=True)
    assert json.loads(sample.content) == dict(INPUT, safety_identifier=pin.safety_identifier)
    assert "cookie" not in sample.headers and "authorization" not in req.headers
    assert "offline-specimen-only" not in repr(sample.headers) + str(sample.url) + sample.content.decode()


def test_ambiguous_evidence_is_not_a_confirmed_provider_failure():
    def request(suffix):
        return meta.prepare(httpx.Request("GET", f"{URL}/{OP}{suffix}"), saved=PIN, current=PIN, operation_id=OP)

    row = dict(id=OP, model="muse-video-2.0", object="video", size="720x1280", seconds="15",
               status="failed", prompt="sample", error=dict(code="service_overloaded", retryable=True))
    for change in (dict(id="video_b"), dict(model="other"), dict(prompt="b"), dict(status="in_progress"),
                   dict(error=None), dict(error={"code": "private text", "retryable": True}),
                   dict(error={"code": "service_overloaded", "retryable": "true"})):
        assert meta.failure_hint(dict(row, **change), read=request(""), saved=PIN, current=PIN) is None
    assert meta.failure_hint(row, read=request("/content"), saved=PIN, current=PIN) is None
    assert meta.failure_hint(row, read=request(""), saved=PIN, current=replace(PIN, account_id="b")) is None


@pytest.mark.parametrize("failure", [None, "service_overloaded", "content_policy_violation", "rotated"])
def test_documented_responses_on_studio_worker(studio, migrated, monkeypatch, failure, tmp_path):
    api, db = studio
    url, body, job = prepare(api, "restart")
    saved = replace(PIN, account_id=ok(api.get(url))["account_id"], job_id=job, version_sha256=body["sha256"])
    connections = {saved.account_id: ("connection-a", 1, "project-a")}  # in-memory grant fixture only
    sent = []
    hints = []

    def simulator(ctx, tools, inputs, record):
        def handle(req):
            account = ctx.payload["account"]
            current = meta.Binding(account, *connections[account], ctx.lease.job_id, ctx.payload["digest"],
                                   hash_payload(inputs))
            with db.connect() as conn:
                call = conn.execute(select(AICall.__table__).where(AICall.job_id == job)).one()
                row = conn.execute(select(Job.__table__).where(Job.id == job)).one()
                created = conn.scalar(select(AuditLog.id).where(AuditLog.entity_type == "muse_mock",
                                      AuditLog.entity_id == job, AuditLog.action == "create"))
                op = (call.provider_meta or {}).get("id")
                if op:
                    assert studio_muse._accepted(conn, row, op)
                    assert not studio_muse._accepted(conn, row, "video_other")
            assert call.account_id == saved.account_id and call.request_sha256 == saved.request_sha256
            assert call.provider == "meta-muse-mock" and call.estimated_cost_micros == 0
            projected = meta.prepare(req, saved=saved, current=current, operation_id=op,
                                     first_submit=created is None and call.state == "SUBMITTING")
            assert projected.url.host == "api.meta.ai" and projected.url.scheme == "https"
            assert projected.headers["authorization"] == "Bearer offline-specimen-only"
            assert "authorization" not in req.headers
            sent.append((projected.method, projected.url.path))
            # Independent fixtures based on the guide, adapted to the pinned vertical recipe.
            resource = dict(type="video", id=OP, object="video", model="muse-video-2.0",
                            created_at=1700000000, size="720x1280", seconds="15")
            if projected.method == "POST":
                assert json.loads(projected.content) == {
                    "model": "muse-video-2.0", "prompt": "sample", "ratio": "9:16",
                    "duration": 15, "resolution": "720p",
                }
                assert record("create", OP)
                return httpx.Response(200, json=dict(resource, status="queued", progress=0))
            assert op == OP
            if projected.url.path.endswith("/content"):
                assert projected.headers["accept"] == "video/mp4"
                assert record("content", op)
                # Only the existing synthetic signal is eligible for the mock Review path.
                return httpx.Response(200, headers={"Content-Type": "video/mp4"}, content=muse._sample(ctx, tools, op))
            assert record("status", op)
            if failure:
                error = dict(code=failure, retryable=failure == "service_overloaded", message="private fixture detail")
                reply = httpx.Response(200, json=dict(resource, status="failed", progress=0, error=error))
                hints.append(meta.failure_hint(reply.json(), read=projected, saved=saved, current=current))
                return reply
            return httpx.Response(200, json=dict(resource, status="completed", progress=100,
                                                completed_at=1700000100, prompt="sample"))

        return httpx.MockTransport(handle)

    monkeypatch.setattr(muse, "simulator", simulator)
    monkeypatch.setattr(studio_muse, "_session", lambda: "first")
    execute(migrated, db, job)
    before = ok(api.get(url))
    op = before["operation_id"]
    assert before["phase"] == "WAIT_RESTART" and op and sent == [("POST", "/v1/videos")]
    db.dispose()
    if failure == "rotated":
        connections[saved.account_id] = ("connection-a", 2, "project-a")
    monkeypatch.setattr(studio_muse, "_session", lambda: "second")
    execute(migrated, db, job)
    view = ok(api.get(url))
    assert view["operation_id"] == op and not view["master"]
    assert api.get(url.replace("gaming", "food")).status_code == 404
    assert ok(api.post(url + "/run", headers=UI, json=body))["job_id"] == job
    assert api.post(f"/api/queue/jobs/{job}/retry", headers=UI).status_code == 409
    reads = [("POST", "/v1/videos"), ("GET", f"/v1/videos/{op}")]
    with db.connect() as conn:
        render = conn.execute(select(Job.id).where(Job.stage == "s2.approval_render")).scalar_one_or_none()
        error = conn.scalar(select(Job.last_error).where(Job.id == job))
    if failure:
        assert view["phase"] == "CHECK_REQUIRED" and not view["review"] and render is None
        assert "private fixture detail" not in str(error) + json.dumps(view)
        if failure == "rotated":
            assert sent == reads[:1] and view["counts"] == dict(create=1, status=0, content=0)
            assert "META_BINDING_CHANGED" in error
        else:
            assert sent == reads and view["counts"] == dict(create=1, status=1, content=0)
            expected = "META_VIDEO_OVERLOADED" if failure == "service_overloaded" else "META_VIDEO_POLICY"
            assert hints == [expected]
        return
    assert render and view["phase"] == "MASTER"
    execute(media_settings(migrated), db, render)
    execute(migrated, db, job)
    ready = ok(api.get(url))
    assert ready["phase"] == "READY" and ready["operation_id"] == op and ready["mode"] == "MOCK"
    assert sent == reads + [("GET", f"/v1/videos/{op}/content")]
    assert ready["counts"] == dict(create=1, status=1, content=1)
    route = (f"/api/accounts/gaming/content-items/{ready['review']['item_id']}"
             f"/approval-renders/{ready['master']['id']}")
    reply = api.get(route)
    assert reply.status_code == 200 and sha256(reply.content).hexdigest() == ready["master"]["sha256"]
    assert api.get(route.replace("gaming", "food")).status_code == 404
    (tmp_path / "master.mp4").write_bytes(reply.content)
    (tmp_path / "receipt.json").write_text(json.dumps(ready, indent=2), encoding="utf-8")
