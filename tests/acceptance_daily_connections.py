"""Run explicitly. Baseline uses Daily. The second test requires the main team’s §H ports."""
from array import array
from hashlib import sha256
from io import BytesIO
import json
import math
import re
from uuid import uuid4
import wave

import pytest
from sqlalchemy import select

from factory.backend.api.app import create_app
from factory.backend.core import ffmpeg
from factory.backend.creative.local_script import validate_shots
from factory.backend.database.models import ContentItem
from factory.backend.jobs.states import ResourceClass
from factory.backend.workers.runner import Worker
from test_creative_library import ROOT, UI, TestClient, character, plan, studio
from test_creative_reference_cut import COLORS, png
from test_pipeline_prepare import media_settings, tools_or_skip
from test_social_daily import DAY, api_daily, ok

CATALOG = "/api/accounts/gaming/connections/tools"
CONSENT = {"confirmed": True, "max_external_cost_usd_micros": 0}
PROFILES = {"ffmpeg-aac96": 96, "ffmpeg-aac128": 128}
MARKS = (1, 6, 11, 14)


def fixture_wav():
    # Four hand-authored onsets, far apart to catch drift across both cuts. No voice claim.
    audio = array("h", [0]) * (15 * 48_000)
    for t in MARKS:
        for i in range(24_000):
            audio[t * 48_000 + i] = round(8600 * math.sin(i * math.pi * 2 * (400 + 30 * t) / 48_000))
    stream = BytesIO()
    with wave.open(stream, "wb") as wav:
        wav.setparams((1, 2, 48_000, 0, "NONE", "PCM"))
        wav.writeframes(audio.tobytes())
    return stream.getvalue()


def post(api, path, body):
    return ok(api.post(path, headers=UI, json=body))


def run_one(settings, engine):
    assert Worker(settings, engine, ResourceClass.CPU, max_jobs=1, idle_exit_s=0).run() == 0


def source_edition(api):
    # A controlled writer answer can't pass paths, tool IDs or permissions to this recipe.
    response = {"shots": [{"scene": "Студия", "action": action, "dialogue": line} for action, line in (
        ("Начало", "Проверим три цвета."), ("Смена", "Отметим смену кадра."), ("Финал", "Сравним результат."))]}
    with pytest.raises(ValueError):
        validate_shots({**response, "command": "ignored"})
    refs = []
    for role, rgb in zip(("front", "three_quarter", "profile"), COLORS, strict=True):
        image = png(rgb)
        data = ok(api.post(f"{ROOT}/references?media=image&rights=OWN", headers=UI, content=image))
        refs.append({"role": role, "digest": data["digest"], "media": "image",
                     "rights": "OWN", "evidence": "Owned synthetic colour fixture"})
    actor, doc = character(api, references=refs)
    blueprint = {**plan(actor), "workflow": "workflow.wf_tech_explainer_15s", "profile": "structured_previs",
                 "language": "ru", "resolution": "480p"}
    for shot, ref, fields in zip(blueprint["shots"], refs, validate_shots(response), strict=True):
        shot.update(fields, bindings=[f"{actor}:{ref['role']}:{ref['digest']}"])
    key = str(uuid4())
    frozen = ok(api.put(f"{ROOT}/plans/{key}?expected=0", headers=UI, json=blueprint))
    daily = api_daily("gaming")
    params = {"day": str(DAY), "plan_id": key, "plan_version": 1, "plan_sha256": frozen["payload"]["sha256"]}
    check = ok(api.get(daily + "/template-preflight", params=params))
    assert check["cost"] == {"provider_charge_micros": 0, "external_calls": False}
    entry = post(api, daily + "/template-prepare", {**params, "preflight_sha256": check["preflight_sha256"]})
    base = daily + f"/entries/{entry['id']}/assembly"
    options = ok(api.get(base + "-options"))
    tone = ok(api.post(f"{ROOT}/references?media=audio&rights=OWN", headers=UI, content=fixture_wav()))
    request = {"packet_sha256": options["packet_sha256"], "choices": [r["digest"] for r in refs],
               "narration": {"digest": tone["digest"], "rights": "OWN", "evidence": "Generated test marks"},
               "confirmed": True, "preflight_sha256": options["template_preflight"]["preflight_sha256"]}
    job = post(api, base, request)["job_id"]
    assert post(api, base, request)["job_id"] == job
    return base, job, actor, doc


def inspect_mp4(tools, path, data):
    path.write_bytes(data)
    common = ["-v", "error", "-protocol_whitelist", "file", "-f", "mov", "-i", path.name]
    checked = ffmpeg.run(tools.ffprobe, common + ["-show_streams", "-show_packets", "-show_data_hash", "sha256",
        "-show_entries", "packet=stream_index,pts,dts,duration,data_hash:stream=index,codec_name,channels,"
        "sample_rate,duration,bit_rate,start_time,time_base,nb_frames", "-of", "json"], cwd=path.parent, timeout=20)
    assert checked.ok
    meta = json.loads(checked.stdout)
    assert sorted(s["codec_name"] for s in meta["streams"]) == ["aac", "h264"]
    audio, = (s for s in meta["streams"] if s["codec_name"] == "aac")
    video, = (s for s in meta["streams"] if s["codec_name"] == "h264")
    assert audio["sample_rate"] == "48000"
    assert all(abs(float(s["duration"]) - 15) <= .045 and abs(float(s["start_time"])) < .002
               for s in meta["streams"])
    packets = [[p[k] for k in ("pts", "dts", "duration", "data_hash")] for p in meta["packets"]
               if p["stream_index"] == video["index"]]
    assert len(packets) == int(video["nb_frames"]) > 0
    decoded = path.with_suffix(".pcm")
    assert ffmpeg.run(tools.ffmpeg, ["-nostdin", "-n", *common, "-map", "0:a:0", "-ac", "1",
                                     "-f", "s16le", decoded.name], cwd=path.parent, timeout=20).ok
    samples = array("h", decoded.read_bytes())
    # First 5 ms window with RMS > 1000 in each region. AAC encoder padding is possible at the end.
    assert abs(len(samples) - 720_000) <= 1024
    active = [sum(n*n for n in samples[i:i+240]) > 240 * 1000**2 for i in range(0, len(samples), 240)]
    onsets = [i*5 for i, loud in enumerate(active) if loud and (not i or not active[i-1])]
    assert len(onsets) == len(MARKS) and all(abs(ms-t*1000) <= 10 for ms,t in zip(onsets, MARKS)), onsets
    return {"video_packets": sha256(json.dumps([video["time_base"], packets]).encode()).hexdigest(),
            "channels": audio["channels"], "bps": int(audio["bit_rate"]), "onset_ms": onsets,
            "frames": len(packets), "sample_count": len(samples)}


def checked_output(api, path, job, tools, target):
    status = ok(api.get(path, params={"job_id": job}))
    assert status["state"] == "COMPLETED" and status["job_id"] == job, status
    receipt = status["receipt"]
    assert receipt["account_slug"] == "gaming" and receipt["approval"] is None
    data = api.get(path + "/video", params={"job_id": job})
    assert data.is_success
    assert receipt["sha256"] == sha256(data.content).hexdigest()
    assert type(receipt["size_bytes"]) is int and receipt["size_bytes"] == len(data.content) > 0
    assert api.get(path.replace("/gaming/", "/food/") + "/video", params={"job_id": job}).status_code == 404
    port = {"sha256": receipt["sha256"], "size_bytes": receipt["size_bytes"]}
    stats = inspect_mp4(tools, target, data.content)
    assert stats["channels"] == 1
    print(json.dumps({"job": job, "packet": receipt["packet_sha256"], "output": port, "media": stats}))
    return receipt, stats


def review(api, path, job, receipt, engine, settings, tools, output):
    handoff = {"job_id": job, "sha256": receipt["sha256"], "audio_intent": "AUDIBLE", "rights_confirmed": True}
    assert api.post(path + "/review", headers=UI, json={**handoff, "rights_confirmed": False}).status_code == 422
    link = post(api, path + "/review", handoff)
    assert post(api, path + "/review", handoff) == link
    item = "/api/accounts/gaming/content-items/" + link["item_id"]
    pin = {"edit_version_id": link["edit_version_id"]}
    post(api, item + "/approval-render", pin)
    run_one(settings, engine)
    master = ok(api.get(item + "/approval-render"))["approval_render"]
    assert master["state"] == "READY" and master["edit_version_id"] == pin["edit_version_id"]
    ref = item + "/approval-renders/" + master["artifact_id"]
    video = api.get(ref)
    assert video.is_success and sha256(video.content).hexdigest() == video.headers["etag"].strip('"')
    assert api.get(ref.replace("/gaming/", "/food/")).status_code == 404
    stats = inspect_mp4(tools, output, video.content)
    with engine.connect() as conn:
        assert conn.execute(select(ContentItem.current_review_decision_id)
                            .where(ContentItem.id == link["item_id"])).one() == (None,)
    print(json.dumps({**link, "artifact": master["artifact_id"], "sha256": sha256(video.content).hexdigest(),
                      "media": stats, "approval": None}))
    return ref, video.content


def test_source_through_exact_review(studio, migrated, tmp_path):
    api, engine = studio
    settings = media_settings(migrated)
    tools = tools_or_skip(settings)
    base, job, *_ = source_edition(api)
    run_one(settings, engine)
    with TestClient(create_app(settings)) as restored:
        receipt, _ = checked_output(restored, base, job, tools, tmp_path / "source.mp4")
        review(restored, base, job, receipt, engine, settings, tools, tmp_path / "master.mp4")



def check_ports(tool, name):
    digest = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
    job = {"type": "string", "pattern": "^[0-9A-HJKMNP-TV-Z]{26}$"}
    for key, fields in [
        ("input_schema", {"source_job_id": job, "source_sha256": digest}),
        ("output_schema", {"sha256": digest, "size_bytes": {"type": "integer", "minimum": 1}}),
    ]:
        port = tool[key]
        assert port["type"] == "object" and port["additionalProperties"] is False
        assert sorted(port["required"]) == sorted(fields) and port["properties"] == fields
    assert tool["provider"] == "ffmpeg" and tool["audio_kbps"] == PROFILES[name]
    assert tool["auth_kind"] == "NONE" and tool["readiness"] == "READY"
    assert re.fullmatch(digest["pattern"], tool["capability_sha256"])
    assert tool["execution"] == "QUEUE" and tool["cancel"] is True
    assert tool["cost"] == {"currency": "USD", "unit": "run", "external_cost_micros": 0}
    assert type(tool["cost"]["external_cost_micros"]) is int and tool["external_calls"] is False


def test_same_source_connection_swap(studio, migrated, tmp_path, monkeypatch):
    api, engine = studio
    settings = media_settings(migrated)
    tools = tools_or_skip(settings)
    catalog = api.get(CATALOG)
    if catalog.status_code == 404 and not hasattr(settings, "daily_edit_connections"):
        pytest.skip("This revision lacks the main team's factory.tools/1 Daily ports")
    data = ok(catalog)
    assert data["schema"] == "factory.tools/1" and data["checked_at"]
    offers = {}
    for name in PROFILES:
        offer, = [t for t in data["tools"] if t["tool_id"] == "daily.finalize" and t["connection_id"] == name]
        check_ports(offer, name)
        offers[name] = offer
    root, job, *_ = source_edition(api)
    run_one(settings, engine)
    original, stats = checked_output(api, root, job, tools, tmp_path / "source.mp4")
    assert stats["frames"] == 360
    path = root + "/workflow"
    muxes, versions, masters, outputs = [], [], {}, set()
    execute = ffmpeg.run

    def trace(binary, args, **options):
        # Record actual finalizer settings. Average rate is misleading for near-silent audio.
        if "-b:a" in args and "-c:v" in args and args[args.index("-c:v") + 1] == "copy":
            muxes.append(args[args.index("-b:a") + 1])
        return execute(binary, args, **options)

    monkeypatch.setattr(ffmpeg, "run", trace)
    for name, tool in offers.items():
        spec = {**CONSENT, "source_job_id": job, "source_sha256": original["sha256"],
                "connection_id": name, "capability_sha256": tool["capability_sha256"],
                "expected_version": len(versions)}
        pin = post(api, path, spec)
        versions.insert(0, pin)
        assert pin["version"] == len(versions)
        assert all(pin[key] == spec[key] for key in ("connection_id", "source_job_id", "source_sha256",
                                                     "capability_sha256"))
        body = {**CONSENT, "version": pin["version"], "sha256": pin["sha256"]}
        with TestClient(create_app(settings)) as restored:
            assert ok(restored.get(path))["versions"] == versions
            key = post(restored, path + "/run", body)["job_id"]
            assert key != job
            run_one(settings, engine)
            saved, media = checked_output(restored, root, key, tools, tmp_path / (name + ".mp4"))
            assert saved["workflow"] == pin and saved["narration"] == original["narration"]
            assert saved["frames"] == original["frames"] and saved["packet_sha256"] == original["packet_sha256"]
            assert media["video_packets"] == stats["video_packets"]
            assert media["onset_ms"] == stats["onset_ms"]
            assert muxes == [f"{PROFILES[name]}k"]
            outputs.add(saved["sha256"])
            print(json.dumps({"connection": name, "job": key, "pin": pin, "actual_rate_arg": muxes.pop(),
                              "actions": [r["action"] for r in saved["segments"]]}))
            result = post(restored, path + "/run", body)
            assert result["job_id"] == key and result["receipt"] == saved and not muxes
            url, content = review(restored, root, key, saved, engine, settings, tools,
                                  tmp_path / (name + "-master.mp4"))
            masters[url] = content
            assert len(masters) == len(versions)
    with TestClient(create_app(settings)) as last:
        for url, content in masters.items():
            assert last.get(url).content == content
        assert ok(last.get(root, params={"job_id": job}))["receipt"] == original
        assert sha256(last.get(root + "/video", params={"job_id": job}).content).hexdigest() == original["sha256"]
    assert len(outputs) == 2 and not muxes
