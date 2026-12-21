"""Opt-in Windows source run. Three pinned extracts, two frozen editions, no network."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from uuid import uuid4
import wave

import pytest

from active_picture_metrics import NAMES, audio, compare, measure
from acceptance_daily_connections import checked_output, fixture_wav, post, review, run_one
from factory.backend.api.app import create_app
from factory.backend.core import ffmpeg
from test_creative_library import ROOT, UI, TestClient, character, plan, studio
from test_pipeline_prepare import media_settings, tools_or_skip
from test_social_daily import DAY, api_daily, ok
from test_oss_active_picture import plate

CLIPS = (
    ("blue.webm", "286df468f39a6375b8e246bafab5f36ed8dcba067910bf3e539519cf7ec01e9b", 270),
    ("piper-denis-ru-master.mp4", "0f7f508c17e95b930b7dd6e86f5fb139e1b273b6c92f9fddeec451176f5a5aea", 854),
    ("tractor.webm", "9aaec0608d7c3128c20061b92f04911c20c4cc85c90d0bb5816b188f65e582d6", 270),
)


def extract(tools, root, work, name, pin, height):
    src = root / name
    assert sha256(src.read_bytes()).hexdigest() == pin
    target = work / (src.stem + ".mp4")
    args = ["-nostdin", "-v", "error", "-n", "-protocol_whitelist", "file",
            "-f", "matroska" if name.endswith(".webm") else "mov", "-i", str(src), "-map", "0:v:0",
            "-vf", f"setpts=PTS-STARTPTS,fps=24,scale=480:{height}:flags=lanczos:{plate.COLOR},setsar=1",
            "-frames:v", "120", "-an", "-c:v", "libx264", "-threads", "2", "-preset", "veryfast",
            "-crf", "17", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_range", "tv", target.name]
    result = ffmpeg.run(tools.ffmpeg, args, cwd=work, timeout=60)
    assert result.ok, result.stderr[-500:]
    assert 0 < target.stat().st_size <= 4 * 1024**2
    return target.read_bytes()


@pytest.mark.parametrize("resolution", ("480p", "720p", "1080p"))
def test_local_plates(studio, migrated, tmp_path, resolution):
    root = os.environ.get("KD_PLATE_FIXTURES")
    if not root:
        pytest.skip("local licensed controls required")
    api, engine = studio
    settings = media_settings(migrated)
    tools = tools_or_skip(settings)
    refs = []
    for src in CLIPS:
        take = extract(tools, Path(root), tmp_path, *src)
        owned = src[2] == 854
        rights = "OWN" if owned else "LICENSED"
        ref = ok(api.post(f"{ROOT}/references?media=video&rights={rights}", headers=UI, content=take))
        assert ref["digest"] == sha256(take).hexdigest()
        refs.append(dict(role="motion", digest=ref["digest"], media="video", rights=rights,
                         evidence="Factory test avatar" if owned else "CC0 Taurus Media Technik " + src[0]))
    tone = ok(api.post(f"{ROOT}/references?media=audio&rights=OWN", headers=UI, content=fixture_wav()))
    actor, _ = character(api, references=refs)
    blueprint = dict(plan(actor), workflow="workflow.wf_tech_explainer_15s", profile="structured_previs",
                     resolution=resolution)
    for shot, ref in zip(blueprint["shots"], refs, strict=True):
        shot.update(bindings=[f"{actor}:motion:{ref['digest']}"])
    key = str(uuid4())
    frozen = ok(api.put(f"{ROOT}/plans/{key}?expected=0", headers=UI, json=blueprint))
    daily = api_daily("gaming")
    query = dict(day=str(DAY), plan_id=key, plan_version=1, plan_sha256=frozen["payload"]["sha256"])
    quote = ok(api.get(daily + "/template-preflight", params=query))
    assert quote["cost"] == {"provider_charge_micros": 0, "external_calls": False}
    entry = post(api, daily + "/template-prepare", {**query, "preflight_sha256": quote["preflight_sha256"]})
    base = daily + f"/entries/{entry['id']}/assembly"
    options = ok(api.get(base + "-options"))
    request = dict(packet_sha256=options["packet_sha256"], choices=[r["digest"] for r in refs],
                   confirmed=True, preflight_sha256=options["template_preflight"]["preflight_sha256"],
                   narration=dict(digest=tone["digest"], rights="OWN", evidence="Owned sync marks only"))
    # A two-second marker on the same clock as the bed. The text occupies the bottom bar.
    line = BytesIO()
    with wave.open(BytesIO(fixture_wav()), "rb") as wav, wave.open(line, "wb") as target:
        target.setparams(wav.getparams())
        target.writeframes(wav.readframes(96_000))
    cue = ok(api.post(f"{ROOT}/references?media=audio&rights=OWN", headers=UI, content=line.getvalue()))
    request["lines"] = [dict(scene_id=options["shots"][i]["scene_id"], visual_sha256=refs[i]["digest"],
                             digest=cue["digest"], rights="OWN", evidence="Test cue", push_in=False, caption=text)
                        for i, text in ((0, "Контроль поля"), (2, "Field check"))]
    job = post(api, base, request)["job_id"]
    assert post(api, base, request)["job_id"] == job
    run_one(settings, engine)
    with TestClient(create_app(settings)) as restored:
        receipt, stats = checked_output(restored, base, job, tools, tmp_path / "source.mp4")
        assert [x["sha256"] for x in receipt["frames"]] == request["choices"]
        assert [(x["start_s"], x["end_s"]) for x in receipt["frames"]] == [(0, 5), (5, 10), (10, 15)]
        assert stats["frames"] == 360
        ref, data = review(restored, base, job, receipt, engine, settings, tools, tmp_path / "master.mp4")
        check_captions(tools, tmp_path)
        record = dict(resolution=resolution, plan=query, job=job, review=ref, inputs=request["choices"],
                      daily=receipt["sha256"], master=sha256(data).hexdigest(), stats=stats)
        record["audio"] = audio(tools, tmp_path, "master.mp4")
        record["scores"] = {}
        for i in (0, 2):
            metrics = measure(tools, tmp_path, "master.mp4", Path(root), i, plan_720=resolution == "720p")
            metrics.pop("edges")
            record["scores"][NAMES[i]] = metrics
        if resolution == "480p":
            # Use only the original takes and audio. No subtitle or master is an input to the scaler.
            record["controls"] = {k: compare(tools, tmp_path, Path(root), k) for k in (2, 4)}
        (tmp_path / "plate.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


def check_captions(tools, work):
    # Only inspect the lower matte on the two landscape shots of the actual Review artifact.
    vf = ("select='lt(n,150)+gte(n,300)',crop=1080:240:0:1500,signalstats,"
          "metadata=mode=print:key=lavfi.signalstats.YMAX:file=captions.log")
    result = ffmpeg.run(tools.ffmpeg, ["-nostdin", "-v", "error", "-n", "-protocol_whitelist", "file",
                        "-f", "mov", "-i", "master.mp4", "-vf", vf, "-an", "-f", "null", "-"],
                        cwd=work, timeout=60)
    assert result.ok
    lines = (work / "captions.log").read_text(encoding="ascii").splitlines()
    visible = [int(line.split("=")[1]) > 120 for line in lines if line.startswith("lavfi.signalstats.YMAX=")]
    assert visible == ([True] * 60 + [False] * 90) * 2
