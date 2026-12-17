"""Exercise an authored Three.js motion clip through the regular offline Creative Library."""
import json
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
from tests.loopback_client import TestClient

from factory.backend.api.app import create_app
from factory.backend.core import ffmpeg
from factory.backend.creative.reference_cut import create_cut
from factory.backend.database.base import make_engine, make_session_factory
from factory.backend.review.service import ReviewError
from factory.backend.services.config_service import seed_from_files
from factory.backend.services.social_daily import production_packet
from test_creative_library import OTHER, ROOT, UI, character, plan
from test_pipeline_prepare import media_settings, tools_or_skip
from test_social_daily import configure, prepare


ROOT_DIR = Path(__file__).resolve().parents[1]
TOOL = ROOT_DIR / "tools" / "pose-motion"


def render_motion(encoder, out):
    node = shutil.which("node")
    assert node, "Install Node.js and run npm ci in tools/pose-motion"
    args = [node, str(TOOL / "render.mjs"), "--poses", str(ROOT_DIR / "docs/oss/OWNED_POSE_REFERENCE_RESULTS.json"),
            "--rig", str(TOOL / "demo-rig.json"), "--sequence", "rest,wave,present,rest",
            "--seconds", "5", "--ffmpeg", str(encoder), "--out", str(out)]
    subprocess.run(args, check=True, timeout=60, capture_output=True)
    return out / "motion"


def verify_hand_pixels(encoder, movie, landmarks, repeats=1):
    """Find both orange hand markers at the coordinates of rest, wave and present."""
    period = len(landmarks["frames"])
    numbers = [cycle*period + frame for cycle in range(repeats) for frame in (0, 40, 79, 119)]
    selection = "+".join(f"eq(n,{n})" for n in numbers)
    w, h = landmarks["canvas"]
    raw = subprocess.check_output([str(encoder), "-v", "error", "-i", str(movie), "-an",
        "-vf", f"select='{selection}',scale={w}:{h}", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        timeout=30)
    assert len(raw) == len(numbers)*w*h*3
    for selected, n in enumerate(numbers):
        for chain in landmarks["frames"][n % period]:
            x, y = map(round, chain[-1])
            pixel = 3*((selected*h+y)*w+x)
            r, g, b = raw[pixel:pixel+3]
            assert r > 210 and 140 < g < 210 and b < 140, (n, x, y, r, g, b)


def test_pose_layer_change_reaches_the_encoded_frame(migrated, tmp_path):
    bins = tools_or_skip(media_settings(migrated))
    encoder = ffmpeg.encoding_binary(bins.ffmpeg, "ffmpeg")
    assert encoder
    fixtures = TOOL / "fixtures"
    track = fixtures / "beacon-depth.json"
    sequence = json.loads(track.read_bytes())["sequence"]
    out = tmp_path / "with-layers"
    subprocess.run(["node", TOOL / "render.mjs", "--poses", fixtures / "beacon-poses.json",
                    "--rig", fixtures / "beacon-rig.json", "--sequence", ",".join(sequence), "--layers", track,
                    "--seconds", "5", "--ffmpeg", encoder, "--out", out], check=True, timeout=60)
    motion = out / "motion"
    assert json.loads((motion/"receipt.json").read_bytes())["layer_track_sha256"] == sha256(track.read_bytes()).hexdigest()
    pixels = subprocess.check_output([encoder, "-v", "error", "-i", motion/"motion.mp4", "-vf",
                                      "select='eq(n,33)+eq(n,34)',crop=2:2:158:209", "-fps_mode", "passthrough",
                                      "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], timeout=30)
    assert len(pixels) == 24
    # Held left hand at the same XY. The first frame shows the blue-grey torso,
    # the next shows the orange hand. Compare actual H.264 pixel values.
    assert pixels[0] < 130 and pixels[2] > pixels[0]
    assert pixels[12] > 210 and pixels[12] > pixels[14] + 70


def test_motion_clip_round_trips_through_account_and_honors_withdrawal(migrated, tmp_path, record_testsuite_property):
    settings = media_settings(migrated)
    bins = tools_or_skip(settings)
    encoder = ffmpeg.encoding_binary(bins.ffmpeg, "ffmpeg")
    assert encoder
    first = render_motion(encoder, tmp_path / "source")
    repeat = render_motion(encoder, tmp_path / "source-replay")
    receipt = json.loads((first / "receipt.json").read_text())
    assert json.loads((repeat / "receipt.json").read_text()) == receipt
    with pytest.raises(subprocess.CalledProcessError) as occupied:
        render_motion(encoder, tmp_path / "source")
    assert b"Output directory already exists" in occupied.value.stderr
    raw = (first / "motion.mp4").read_bytes()
    digest = sha256(raw).hexdigest()
    assert digest == receipt["mp4_sha256"] == sha256((repeat / "motion.mp4").read_bytes()).hexdigest()
    points = (first / "landmarks.json").read_bytes()
    assert sha256(points).hexdigest() == receipt["landmarks_sha256"]
    verify_hand_pixels(encoder, first / "motion.mp4", json.loads(points))

    engine = make_engine(settings.db_url)
    with make_session_factory(engine).begin() as session:
        seed_from_files(session, settings.configs_dir)
    choices = [digest]*3
    with TestClient(create_app(settings)) as api:
        upload = api.post(ROOT+"/references?media=video&rights=OWN", headers=UI, content=raw)
        assert upload.status_code == 200 and upload.json()["digest"] == digest, upload.text
        ref = {"role":"action", "media":"video", "digest":digest, "duration_s":5, "rights":"OWN",
               "evidence":"Authored Factory test gestures and original Studio armature"}
        actor, payload = character(api, references=[ref])
        draft = plan(actor)
        draft.update(profile="structured_previs", resolution="480p", ratio="1:1")
        for shot in draft["shots"]:
            shot.update(action="Show the authored gestures", bindings=[f"{actor}:action:{digest}"])
        sheet = str(uuid4())
        save = api.put(f"{ROOT}/plans/{sheet}?expected=0", headers=UI, json=draft)
        assert save.status_code == 200, save.text
        configure(api, "gaming", sheet)
        entry = prepare(api, "gaming")["id"]
        packet = production_packet(engine, "gaming", entry)
        cut = create_cut(settings, engine, "gaming", packet, choices, tmp_path / "first")
        assert [(f["sha256"], f["character_version"], f["rights"]) for f in cut["frames"]] == [(digest,1,"OWN")]*3
        assert all(f["character_id"] == actor and f["role"] == "action" for f in cut["frames"])
        assert cut["duration_s"] == 15 and cut["fps"] == 24
        verify_hand_pixels(encoder, tmp_path / "first" / "cut" / cut["output"], json.loads(points), repeats=3)
    engine.dispose()
    restarted = make_engine(settings.db_url)
    with TestClient(create_app(settings)) as api:
        assert api.get(f"{OTHER}/documents/character/{actor}").status_code == 404
        assert production_packet(restarted, "gaming", entry) == packet
        assert create_cut(settings, restarted, "gaming", packet, choices, tmp_path / "replay") == cut
        with pytest.raises(ReviewError, match="CUT_PACKET_INVALID"):
            create_cut(settings, restarted, "food", packet, choices, tmp_path / "foreign")
        withdrawn = api.put(f"{ROOT}/characters/{actor}?expected=1", headers=UI, json={**payload,"references":[]})
        assert withdrawn.status_code == 200, withdrawn.text
        with pytest.raises(ReviewError, match="CUT_REFERENCE_PERMISSION_REQUIRED"):
            create_cut(settings, restarted, "gaming", packet, choices, tmp_path / "withdrawn")
    restarted.dispose()
    assert not (tmp_path / "foreign").exists() and not (tmp_path / "withdrawn").exists()
    record_testsuite_property("motion_sha256", digest)
    record_testsuite_property("landmarks_sha256", receipt["landmarks_sha256"])
    record_testsuite_property("reference_cut_sha256", cut["sha256"])
