"""Explicit acceptance for a local guide and a mock-only returned take. No external API."""
from copy import deepcopy
from hashlib import sha256
import json

import pytest
from sqlalchemy import select

import acceptance_blender_offline as geometry
from acceptance_daily_connections import checked_output, fixture_wav, post, review, run_one
from acceptance_reference_board import LABELS, ROLES, click_track, png, swatch
from factory.backend.ai.registry import ProviderRegistry
from factory.backend.api.app import create_app
from factory.backend.core import ffmpeg
from factory.backend.core.ids import hash_payload
from factory.backend.creative.media_provider import ReplicateWan
from factory.backend.creative.models import CreativeReference
from factory.backend.database.models import Account
from test_creative_library import ROOT, UI, TestClient, studio
from test_oss_director_cards import cards
from test_pipeline_prepare import media_settings, tools_or_skip
from test_social_daily import api_daily, configure, ok, prepare


def sha(data):
    return sha256(data).hexdigest()


def manifest(api, engine, tools, root):
    guide = json.loads((root / "guide.json").read_text(encoding="utf-8"))
    key = guide["source_plan_id"]
    path = ROOT + "/documents/plan/" + key
    frozen = ok(api.get(path + "?version=1"))
    doc = frozen["payload"]["document"]
    assert doc["account"] == "gaming" and hash_payload(doc) == guide["source_plan_sha256"]
    assert frozen == ok(api.get(path)) and geometry.direction(frozen) == guide["direction"]
    take = doc["plan"]["shots"][1]
    packet = doc["shots"][1]
    assert take["duration"] == 5
    info = ffmpeg.run(tools.ffprobe, ["-v", "error", "-protocol_whitelist", "file", "-f", "mov",
        "-show_entries", "stream=codec_name,width,height,nb_frames,duration", "-of", "json", "guide.mp4"],
        timeout=20, cwd=root)
    assert info.ok
    video, = json.loads(info.stdout)["streams"]
    assert video == dict(codec_name="h264", width=640, height=640, nb_frames="80", duration="5.000000")
    blob = (root / "guide.mp4").read_bytes()
    assert sha(blob) == guide["sha256"]
    assets = {sha(blob): blob}
    references = []
    with engine.connect() as conn:
        account = conn.scalar(select(Account.id).where(Account.slug == "gaming"))
        for i, binding in enumerate(packet["references"]):
            digest = binding["digest"]
            data = conn.scalar(select(CreativeReference.data).where(
                CreativeReference.account_id == account, CreativeReference.digest == digest))
            assert data == png(swatch(i)) and sha(data) == digest
            assert binding["rights"] == "OWN" and binding["evidence"] and binding["role"] == ROLES[i]
            assets[digest] = data
            references.append(dict(slot=f"@Image{i+1}", label=LABELS[i], **binding))
    assert len(references) == 5 and len(assets) == 6
    track = click_track(120)
    assets[sha(track)] = track
    template, pin = cards.preview("reference", "en", dict(product="blue box", motion="track the coral ball"),
                                  reference=references[1]["digest"])
    scope = dict(account="gaming", plan_id=key, plan_version=1, plan_sha256=guide["source_plan_sha256"],
                 scene_id=take["scene_id"])
    prompt = (template.messages[1].content + "\n" + take["action"] +
              " Follow @Video1. @Image1 ball, @Image2 box, @Image3 studio, @Image4 light, @Image5 finish."
              " Use @Audio1 as a timing guide.")
    markers = [dict(object_id=label, color=color, digest=references[i]["digest"], slot=references[i]["slot"])
               for i, (label, color) in enumerate(guide["direction"]["objects"])]
    data = {"schema": "fixture.cinematic/1", "scope": scope, "prompt": prompt, "template": pin,
            "images": references, "markers": markers, "seconds": 5, "ratio": "1:1",
            "guide": dict(slot="@Video1", digest=sha(blob), rights="OWN", origin="Local Blender 5.3",
                          format="video/mp4", bytes=len(blob), width=640, height=640, fps=16),
            "audio": dict(slot="@Audio1", digest=sha(track), rights="OWN", origin="Synthetic clicks",
                          format="audio/wav", seconds=5), "external_calls": False, "permissions": []}
    return data, assets


class Echo:
    """Compare with the freshly assembled trusted envelope, never with a caller-provided grant."""
    def __init__(self, instance_id, trusted):
        self.instance_id = instance_id
        self.pin = hash_payload(trusted)
        self.calls = 0

    def receive(self, data, blobs):
        if self.instance_id not in ("fixture_a", "fixture_b"):
            raise ValueError("unsupported references")
        if data["external_calls"] is not False or data["permissions"]:
            raise ValueError("fixture cannot submit")
        if data["seconds"] != 5 or data["guide"]["bytes"] >= 4 * 1024**2:
            raise ValueError("local pilot limit")
        if len(set(m["color"] for m in data["markers"])) != len(data["markers"]):
            raise ValueError("duplicate marker")
        if hash_payload(data) != self.pin:
            raise ValueError("binding changed")
        resources = [data["guide"], *data["images"], data["audio"]]
        expected = {r["digest"] for r in resources}
        if set(blobs) != expected or any(sha(blobs[k]) != k for k in expected):
            raise ValueError("bytes changed")
        self.calls += 1
        return blobs[data["guide"]["digest"]]


def exercise(data, blobs):
    a, b = Echo("fixture_a", data), Echo("fixture_b", data)
    providers = ProviderRegistry([a, b])
    for change in (
        lambda p: p["scope"].update(account="food"), lambda p: p["scope"].update(scene_id="foreign"),
        lambda p: p["scope"].update(plan_version=2), lambda p: p["images"][1].update(rights="EXPIRED"),
        lambda p: p["images"][1].update(character_version=2), lambda p: p["images"].pop(),
        lambda p: p["markers"][1].update(color=p["markers"][0]["color"]),
        lambda p: p["markers"].reverse(), lambda p: p["guide"].update(format="application/octet-stream"),
        lambda p: p["guide"].update(bytes=4 * 1024**2), lambda p: p.update(seconds=16),
        lambda p: p.update(permissions=["network"]), lambda p: p.update(command="ignored"),
        lambda p: p.update(external_calls=True)):
        bad = deepcopy(data)
        change(bad)
        with pytest.raises(ValueError):
            a.receive(bad, blobs)
    for wrong in ({**blobs, data["guide"]["digest"]: b"changed"}, {}):
        with pytest.raises(ValueError):
            a.receive(data, wrong)
    # ReplicateWan.inputs takes text and ratio only. No fallback to a text-only submission.
    with pytest.raises(ValueError, match="unsupported"):
        Echo(ReplicateWan.provider, data).receive(data, blobs)
    assert a.calls == b.calls == 0
    inputs = [providers.get(k).receive(data, blobs) for k in providers.ids()]
    assert a.calls == b.calls == 1 and inputs[0] == inputs[1]
    return inputs[0]


def check_take(tools, root, filename):
    """Compare the two markers on the final timeline to the three guide frames."""
    import numpy as np
    raw = root / (filename + ".ticks.rgb")
    result = ffmpeg.run(tools.ffmpeg, ["-nostdin", "-v", "error", "-n", "-protocol_whitelist", "file",
        "-i", filename, "-vf",
        # A format change can reinitialize local frame counters. Use absolute ticks.
        r"fps=16,select=eq(pts\,80)+eq(pts\,120)+eq(pts\,159),crop=iw:iw:0:(ih-iw)/2,scale=256:256",
        "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo", raw.name], timeout=40, cwd=root)
    assert result.ok, result.stderr
    centers = json.loads((root / "guide.json").read_text(encoding="utf-8"))["centers"]
    frames = np.fromfile(raw, dtype=np.uint8).reshape((3, 256, 256, 3)).astype(int)
    deltas = []
    for frame, expected in zip(frames, centers, strict=True):
        r, g, b = frame.transpose(2, 0, 1)
        masks = ((r > 110) & (r > g * 1.65) & (r > b * 1.5),
                 (b > 100) & (b > r * 2) & (b > g * 1.25))
        for mask, (cx, cy) in zip(masks, expected, strict=True):
            y, x = np.where(mask)
            assert x.size > 320
            error = max(abs(float(x.mean()) - cx * .4), abs(float(y.mean()) - cy * .4))
            deltas.append(round(error, 2))
    assert max(deltas) <= 5, deltas
    return deltas


def finish(studio, migrated, tmp_path):
    api, engine = studio
    settings = media_settings(migrated)
    tools = tools_or_skip(settings)
    data, blobs = manifest(api, engine, tools, tmp_path)
    output = exercise(data, blobs)
    (tmp_path / "manifest.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    scope = data["scope"]
    configure(api, "gaming", scope["plan_id"])
    entry = prepare(api, "gaming")
    base = api_daily("gaming") + f"/entries/{entry['id']}/assembly"
    options = ok(api.get(base + "-options"))
    middle = options["shots"][1]
    assert middle["scene_id"] == scope["scene_id"]
    digest = ok(api.post(ROOT + "/references?media=video&rights=OWN", headers=UI, content=output))["digest"]
    assert digest == data["guide"]["digest"]
    grant = {"packet_sha256": options["packet_sha256"], "scene_id": scope["scene_id"],
             "direction_sha256": middle["direction_sha256"], "digest": digest, "rights": "OWN",
             "provider": "Offline Blender preview echo", "evidence": "Owned geometric test render",
             "fictional_visual_only": True}
    assert api.post(base + "/returned-takes", headers=UI,
                    json={**grant, "direction_sha256": "0"*64}).status_code == 409
    receipt = post(api, base + "/returned-takes", grant)
    assert receipt == post(api, base + "/returned-takes", grant)
    available = ok(api.get(base + "-options"))["shots"]
    assert [any(o["digest"] == digest for o in s["options"]) for s in available] == [False, True, False]
    tone = ok(api.post(ROOT + "/references?media=audio&rights=OWN", headers=UI, content=fixture_wav()))
    choices = [data["images"][0]["digest"], digest, data["images"][1]["digest"]]
    request = dict(packet_sha256=grant["packet_sha256"], choices=choices, confirmed=True,
                   narration=dict(digest=tone["digest"], rights="OWN", evidence="Owned synthetic timing marks"))
    job = post(api, base, request)["job_id"]
    assert post(api, base, request)["job_id"] == job
    run_one(settings, engine)
    with TestClient(create_app(settings)) as restored:
        saved, _ = checked_output(restored, base, job, tools, tmp_path / "assembly.mp4")
        ref, video = review(restored, base, job, saved, engine, settings, tools, tmp_path / "review.mp4")
        result = dict(scope=scope, manifest_sha256=hash_payload(data), guide_sha256=digest, mock_only=True,
                      grant=receipt["grant_sha256"], job=job, packet=grant["packet_sha256"],
                      assembly_sha256=saved["sha256"], review=ref, master_sha256=sha(video), decision=None,
                      assembly_errors_px=check_take(tools, tmp_path, "assembly.mp4"),
                      master_errors_px=check_take(tools, tmp_path, "review.mp4"))
        (tmp_path / "receipt.json").write_text(json.dumps(result, indent=2), encoding="utf-8")


def test_cinematic(studio, migrated, tmp_path):
    geometry.test_blender_fixture(studio, migrated, tmp_path)
    finish(studio, migrated, tmp_path)
