"""A second server-side test adapter over the existing local queue and encoder."""

from hashlib import sha256

import pytest
from sqlalchemy import func, select

from factory.backend.ai.registry import ProviderRegistry
from factory.backend.creative.models import CreativeReference
from factory.backend.database.models import ContentItem
from factory.backend.review.service import ReviewError
from factory.backend.services import connection_tools as tools
from test_creative_library import studio  # noqa: F401
from test_creative_reference_cut import story  # noqa: F401
from test_edit_workflow import CATALOG, post, run_body, saved, worker  # noqa: F401
from test_social_daily import ok


class RecordingFinalizer:
    """Different implementation with no access to the Job, DB, filenames or full receipt."""

    instance_id = "test-host-128"

    def __init__(self):
        self.calls = []

    def describe(self, account, builds, error):
        descriptor = tools.LocalFinalizer(self.instance_id, 128).describe(account, builds, error)
        return dict(descriptor, display_name="Test adapter")

    def finalize(self, source, encode):
        assert set(source) == {"source_job_id", "source_sha256"}
        response = encode(source, audio_kbps=128)
        assert set(response) == {"sha256", "size_bytes"}
        self.calls.append((source, response))
        return dict(response)


def test_replace_the_implementation_on_a_saved_assembly(story, saved, monkeypatch):
    api, engine, *_ = story
    settings, root, source, offer = saved
    path = root + "/workflow"
    a = post(api, path, offer(0))
    first = post(api, path + "/run", run_body(a))["job_id"]
    worker(settings, engine)
    first_view = ok(api.get(root, params={"job_id": first}))
    assert first_view["state"] == "COMPLETED"
    replacement = RecordingFinalizer()
    monkeypatch.setattr(tools, "_LOCAL", ProviderRegistry([tools._LOCAL.get("ffmpeg-aac96"), replacement]))
    item, = [item for item in ok(api.get(CATALOG))["tools"] if item["connection_id"] == replacement.instance_id]
    b = post(api, path, dict(offer(1), connection_id=item["connection_id"],
                            capability_sha256=item["capability_sha256"]))
    assert b["version"] == 2 and a["source_job_id"] == b["source_job_id"]
    job = post(api, path + "/run", run_body(b))["job_id"]
    assert replacement.calls == [] and job != first
    worker(settings, engine)
    assert post(api, path + "/run", run_body(b))["job_id"] == job
    trace = ok(api.get(path + "/run", params={"version": 2, "sha256": b["sha256"]}))
    assert trace["connection_id"] == replacement.instance_id and trace["state"] == "COMPLETED"
    assert trace["run_id"] == job and trace["review"] is None
    data = api.get(root + "/video", params={"job_id": job})
    assert data.status_code == 200
    output = {"sha256": sha256(data.content).hexdigest(), "size_bytes": len(data.content)}
    assert replacement.calls == [({"source_job_id": a["source_job_id"], "source_sha256": source["sha256"]}, output)]
    assert output == trace["output"] and output["sha256"] != first_view["receipt"]["sha256"]
    receipt = ok(api.get(root, params={"job_id": job}))["receipt"]
    assert [s["action"] for s in receipt["segments"]] == ["reuse"] * 3
    assert receipt["narration"] == source["narration"]
    assert ok(api.get(root, params={"job_id": first})) == first_view
    assert api.get(root.replace("gaming", "food") + "/video", params={"job_id": job}).status_code == 404


@pytest.mark.parametrize(("fault", "error", "renders"), [
    ("scope", "CUT_TOOL_INCOMPATIBLE", 0), ("input", "CUT_TOOL_INCOMPATIBLE", 0),
    ("profile", "CUT_TOOL_INCOMPATIBLE", 0), ("float", "CUT_TOOL_INCOMPATIBLE", 0),
    ("timeout", "CUT_TOOL_TIMEOUT", 0), ("forged", "CUT_OUTPUT_CHANGED", 0),
    ("extra", "CUT_OUTPUT_CHANGED", 1), ("digest", "CUT_OUTPUT_CHANGED", 1),
    ("bool", "CUT_OUTPUT_CHANGED", 1), ("twice", "CUT_TOOL_INCOMPATIBLE", 1),
])
def test_local_port_is_closed_and_one_shot(monkeypatch, fault, error, renders):
    adapter = RecordingFinalizer()
    calls, retained = [], []
    pin = dict(connection_id=adapter.instance_id, source_job_id="A" * 26, source_sha256="b" * 64, audio_kbps=128)
    expected = {"sha256": "c" * 64, "size_bytes": 1}

    def render(*, audio_kbps):
        calls.append(audio_kbps)
        return dict(expected, private_metadata="never forwarded")

    def faulty(source, encode):
        retained.append((dict(source), encode))
        if fault == "timeout":
            raise TimeoutError("do not expose a path")
        if fault == "forged":
            return expected
        if fault == "scope":
            source["another_account"] = "denied"
        if fault == "input":
            source["source_sha256"] = "e" * 64
        result = encode(source, audio_kbps={"profile": 96, "float": 128.0}.get(fault, 128))
        if fault == "twice":
            return encode(source, audio_kbps=128)
        return {**result, **{"extra": {"url": "invalid"}, "digest": {"sha256": "d" * 64},
                            "bool": {"size_bytes": True}}[fault]}

    monkeypatch.setattr(adapter, "finalize", faulty)
    monkeypatch.setattr(tools, "_LOCAL", ProviderRegistry([adapter]))
    with pytest.raises(ReviewError) as caught:
        tools.execute(pin, render)
    assert caught.value.code == error and "path" not in str(caught.value)
    request, late = retained[0]
    with pytest.raises(ReviewError):
        late(request, audio_kbps=128)
    assert calls == [128] * renders and pin["source_sha256"] == "b" * 64


def test_bad_receipt_fails_before_commit_and_preserves_original(story, saved, monkeypatch):
    api, engine, *_ = story
    settings, root, source, offer = saved
    path = root + "/workflow"
    adapter = RecordingFinalizer()
    monkeypatch.setattr(tools, "_LOCAL", ProviderRegistry([adapter]))
    tool, = ok(api.get(CATALOG))["tools"]
    current = dict(offer(0), connection_id=adapter.instance_id, capability_sha256=tool["capability_sha256"])
    pin = post(api, path, current)
    job = post(api, path + "/run", run_body(pin))["job_id"]

    def counts():
        with engine.connect() as conn:
            return tuple(conn.scalar(select(func.count()).select_from(table))
                         for table in (CreativeReference, ContentItem))

    def wrong(source, encode):
        reply = encode(source, audio_kbps=128)
        return {**reply, "sha256": "0"*64}

    monkeypatch.setattr(adapter, "finalize", wrong)
    before = counts()
    worker(settings, engine)
    status = ok(api.get(path + "/run", params={"version": 1, "sha256": pin["sha256"]}))
    assert status["state"] == "FAILED" and status["error_code"] == "CUT_OUTPUT_CHANGED"
    assert status["run_id"] == job and status["output"] is None and status["review"] is None
    assert counts() == before
    assert ok(api.get(root, params={"job_id": pin["source_job_id"]}))["receipt"] == source
    assert post(api, path + "/run", run_body(pin))["job_id"] == job


@pytest.mark.parametrize("change", [
    {"execution": "NETWORK"}, {"resource": "GPU"}, {"auth_kind": "OAUTH"},
    {"format": "application/json"}, {"cancel": False}, {"mux_timeout_s": None}, {"audio_kbps": 128.0},
])
def test_unsupported_runtime_cannot_use_an_old_pin(monkeypatch, change):
    offer = tools.LocalFinalizer("local", 128).describe("account", {}, None)
    monkeypatch.setattr(tools, "inspect", lambda *args, **kwargs: [offer | change])
    with pytest.raises(ReviewError) as caught:
        tools.resolve(None, "gaming", "account", offer)
    assert caught.value.code == "CUT_TOOL_INCOMPATIBLE"
