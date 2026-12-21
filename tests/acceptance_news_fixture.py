"""Explicit Windows acceptance. Only synthetic decisions and mock adapters in a fresh test DB."""
from hashlib import sha256
import json

import httpx
import pytest
from tests.loopback_client import TestClient

import master_helpers as masters
from selection_helpers import doc_from_words
from test_oss_news_fixture import draft
from test_pipeline_prepare import env as prepare_env, tools_or_skip
from test_s2_approval import approve, decisions_of
from test_social_hub import actor_overview, body, destination, run_job, schedule
from factory.backend.ai import providers
from factory.backend.ai.contract import ChatMessage, ChatRequest
from factory.backend.api.app import create_app
from factory.backend.core import ffmpeg
from factory.backend.core.ids import utcnow
from factory.backend.creative.local_script import SCHEMA, validate_shots
from factory.backend.database.base import make_session_factory
from factory.backend.jobs import social_journal
from factory.backend.services import social_hub
from factory.backend.jobs.queue import JobQueue
from factory.backend.review.service import ReviewError, create_version
from factory.backend.services.config_service import resolve_for_account


def script(monkeypatch, data):
    assert (data["event"], data["when"], data["lanes"]) == ("bridge-opening", "2026-12-21T06:00:00+00:00", 2)
    copy = {"shots": [
        {"scene": "Мост", "action": "Выделить две полосы",
         "dialogue": "Учебный выпуск. Двадцать первого декабря на мосту открыли две полосы."},
        {"scene": "Часы", "action": "Указать часовой пояс",
         "dialogue": "По всемирному времени движение по мосту открыли в шесть утра."},
        {"scene": "Источники", "action": "Сопоставить время сообщений",
         "dialogue": "Два источника сообщили об открытии позднее. Это «Бюро» и «Север»."}]}
    projected = {k: data[k] for k in ("event", "when", "lanes")}
    projected["reported"] = [{k: s[k] for k in ("publisher", "published")} for s in data["sources"]]
    payload = json.dumps(projected, ensure_ascii=False, sort_keys=True)

    def simulate(req):
        assert str(req.url) == "https://fixture.invalid/v1/chat/completions"
        packet = json.loads(req.content)
        assert not packet.get("tools") and packet["response_format"]["type"] == "json_schema"
        assert packet["messages"] == [{"role": "user", "content": payload}]
        assert all(s not in payload for s in ("CANARY", "test-only", "https:", "request_id"))
        return httpx.Response(200, json={"model": "news-fixture", "choices": [
            {"message": {"content": json.dumps(copy)}, "finish_reason": "stop"}]})

    monkeypatch.setattr(providers, "read_credential", lambda *_: "test-only")
    adapter = providers.AnyModelProvider("https://fixture.invalid/v1", instance_id="fixture", paid=False,
                                         transport=httpx.MockTransport(simulate))
    request = ChatRequest((ChatMessage("user", payload),), response_schema=SCHEMA, schema_id="news.v1")
    reply = adapter.complete("news-fixture", request, structured_output=True)
    parsed = json.loads(reply.text)
    shots = validate_shots(parsed)
    assert parsed == copy  # fixture oracle only, no claim of general fact verification
    return shots


def test_news_receipt(prepare_env, monkeypatch, tmp_path):
    data = draft()
    shots = script(monkeypatch, data)
    tokens = " ".join(row["dialogue"] for row in shots).split()
    assert len(tokens) == 30
    words = [(i * 500_000, (i + 1) * 500_000, word, 1.0)
             for i, word in enumerate(tokens + ["После", "выпуска", "идёт", "технический", "контроль."] * 8)]
    doc = doc_from_words(words, duration_us=36_000_000, language="ru", seg_words=10)
    settings, engine, account = prepare_env
    tools = tools_or_skip(settings)
    source = tmp_path / "owned.mp4"
    raw = ffmpeg.run(tools.ffmpeg, ["-hide_banner", "-loglevel", "error", "-n", "-f", "lavfi", "-i",
        "testsrc2=size=320x180:rate=30:duration=36", "-f", "lavfi", "-i",
        "sine=frequency=440:sample_rate=48000:duration=36", "-c:v", "libx264", "-preset", "ultrafast",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(source)], timeout=180)
    assert raw.ok, raw.stderr
    with monkeypatch.context() as patch:
        patch.setattr(masters, "FEW", doc)
        env = masters.harness(prepare_env, source)
    item = env.items[0]
    current = masters.item_row(env, item["id"])
    version = create_version(engine, env.paths, account, item["id"], client_request_id="news-test-15s",
        expected_item_version=current["version"], based_on_version_id=current["current_edit_version_id"],
        first_word=0, last_word=29, framing_policy="CENTER", captions_enabled=True)["version"]
    masters.request(env, item, version["id"])
    ctx = masters.render_ctx(env)
    outcome = masters.run(ctx)
    JobQueue(engine).complete(ctx.lease, outcome)
    artifact = masters.artifact_row(env, outcome["artifact_id"])
    path = "/api/accounts/gaming/content-items/" + item["id"]
    with TestClient(create_app(settings)) as api:
        mp4 = api.get(path + "/approval-renders/" + artifact["id"])
        srt = api.get(path + "/edit/versions/" + version["id"] + "/captions.srt")
        assert mp4.is_success and srt.is_success
        assert sha256(mp4.content).hexdigest() == artifact["sha256"]
        assert api.get(path.replace("/gaming/", "/food/") + "/approval-renders/" + artifact["id"]).status_code == 404
        actual = " ".join(line for line in srt.text.splitlines() if not line.isdigit() and "-->" not in line)
        assert actual.split() == tokens
        (tmp_path / "review.mp4").write_bytes(mp4.content)
        (tmp_path / "review.srt").write_bytes(srt.content)
    assert not decisions_of(env, item["id"])
    assert actor_overview(env)["mode"] == "MOCK"
    with make_session_factory(engine)() as session:
        env.timezone = resolve_for_account(session, "gaming")[1].config.account.timezone
    env.now = utcnow()
    monkeypatch.setattr(social_hub, "utcnow", lambda: env.now)
    monkeypatch.setattr(social_journal, "utcnow", lambda: env.now)
    env.master = {"item_id": item["id"], "edit_id": version["id"], "artifact_id": artifact["id"],
                  "decision_id": version["id"], "sha256": artifact["sha256"], "rights_version": 1}
    plan = body(env, destination(env))
    plan["request_id"] = data["request_id"]
    plan["targets"][0]["text"] = ("Учебный пример. Две полосы открыты 21.12.2026 в 06:00 UTC. "
                                  + " ".join(s["publisher"] + " " + s["url"] for s in data["sources"]))
    with pytest.raises(ReviewError) as missing:
        schedule(env, plan)
    assert missing.value.code == "APPROVAL_REQUIRED"
    # This is the repository's synthetic social fixture, isolated from every owner master.
    approve(env, item, version["id"], artifact["id"])
    decision, = decisions_of(env, item["id"])
    env.master["decision_id"] = decision["id"]
    with pytest.raises(ReviewError) as too_long:
        schedule(env, plan)
    assert too_long.value.code == "SOCIAL_INVALID_TEXT"
    links = " ".join(s["publisher"] + " " + s["url"] for s in data["sources"])
    plan["targets"][0]["text"] = "Тест. 21.12.26 06:00 UTC. Мост, 2 полосы. " + links
    job, = schedule(env, plan)
    result = run_job(env, job)
    assert result["state"] == "COMPLETED" and result["post_id"].startswith("mock:X:")
    assert schedule(env, plan) == [job]
    with pytest.raises(ReviewError) as changed:
        schedule(env, {**plan, "targets": [{**plan["targets"][0], "text": "Исправление"}]})
    assert changed.value.code == "SOCIAL_REQUEST_CONFLICT"
    assert len(actor_overview(env)["jobs"]) == 1
    receipt = {"draft": data, "shots": shots, "master": env.master, "mock": result["post_id"],
               "job": job, "caption_sha256": sha256(srt.content).hexdigest(), "text": plan["targets"][0]["text"]}
    (tmp_path / "receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    print(job, artifact["sha256"])
