"""Windows acceptance for the stand-alone prototype (opt-in, FFmpeg required)."""
import json
import os
from pathlib import Path
import runpy
import subprocess
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from factory.backend.api.app import create_app
from factory.backend.core import ffmpeg
from factory.backend.database.base import make_engine, make_session_factory
from factory.backend.jobs.retry import PermanentJobError
from factory.backend.services.config_service import seed_from_files

from test_creative_library import ROOT, UI, character

BUILD_DRAFT = runpy.run_path(str(Path(__file__).resolve().parents[1]
                              / "tools/oss-probes/reference_video_draft.py"))["build_draft"]
EDGES = [0, 27, 58, 87, 120]
WIDTH, HEIGHT = 160, 96


def _record_control(source, encoder, variable):
    buffer = bytearray()
    for level, first, last in zip((12, 242, 22, 222), EDGES, EDGES[1:]):
        for ordinal in range(first, last):
            image = bytearray([level]) * (WIDTH * HEIGHT)
            for bit in range(7):
                x = 4 + 19 * bit
                mark = bytes([245 if ordinal & (1 << bit) else 12]) * 14
                for row in range(72, 92):
                    offset = row * WIDTH + x
                    image[offset:offset + 14] = mark
            buffer.extend(image)
    graph = (["-vf", "settb=1/24000,setpts=(N+floor(N/30)*4)*1001", "-fps_mode", "vfr", "-enc_time_base", "1:24000"]
             if variable else [])
    subprocess.run([str(encoder), "-v", "error", "-f", "rawvideo", "-pix_fmt", "gray", "-s", "160x96",
                    "-framerate", "24000/1001", "-i", "-", *graph, "-c:v", "libx264", "-threads", "1",
                    "-preset", "ultrafast", "-crf", "12", "-pix_fmt", "yuv420p", "-an",
                    "-video_track_timescale", "24000", str(source)], input=buffer, timeout=30, check=True)


def _read_ordinal(encoder, image):
    picture = subprocess.check_output([str(encoder), "-v", "error", "-i", str(image), "-frames:v", "1",
                                       "-pix_fmt", "gray", "-threads", "1", "-f", "rawvideo", "-"], timeout=10)
    return sum(int(picture[246 * 480 + 3 * (11 + bit * 19)] > 128) << bit for bit in range(7))


def test_reference_draft_timing_pixels_and_immutable_edit(migrated, tmp_path):
    location = os.environ.get("FACTORY_FFMPEG_DIR")
    assert location, "Set FACTORY_FFMPEG_DIR to the local FFmpeg installation"
    tools = ffmpeg.locate([Path(location)])
    encoder = ffmpeg.encoding_binary(tools.ffmpeg, "ffmpeg")
    assert encoder and tools.ffprobe
    workspace = tmp_path / "Контрольные кадры 01"
    workspace.mkdir()
    broken = workspace / "Битый ролик.mp4"
    broken.write_bytes(b"not an MP4")
    failed_output = workspace / "Черновик без результата"
    with pytest.raises(PermanentJobError, match="REFERENCE_DECODE_FAILED"):
        BUILD_DRAFT(broken, failed_output, tools, uuid4())
    assert not failed_output.exists()
    engine = make_engine(migrated.db_url)
    try:
        with make_session_factory(engine).begin() as session:
            seed_from_files(session, migrated.configs_dir)
        with TestClient(create_app(migrated)) as account:
            actor, _ = character(account)
            for variable in (False, True):
                suffix = "VFR" if variable else "CFR"
                source, output = workspace / f"Демонстрация {suffix}.mp4", workspace / f"Черновик {suffix}"
                _record_control(source, encoder, variable)
                evidence = BUILD_DRAFT(source, output, tools, actor)
                assert evidence["decoded_frame_count"] == 120 and not evidence["has_audio"]
                assert evidence["video_time_base"] == "1/24000"
                scenes = evidence["scenes"]
                assert [(s["start_frame"], s["end_frame_exclusive"]) for s in scenes] == list(zip(EDGES, EDGES[1:]))
                for scene in scenes:
                    first, end = scene["start_frame"], scene["end_frame_exclusive"]
                    assert [f["ordinal"] for f in scene["frames"]] == [first, (first + end - 1) // 2, end - 1]
                    for frame in scene["frames"]:
                        ordinal = frame["ordinal"]
                        expected_pts = (ordinal + (ordinal // 30 * 4 if variable else 0)) * 1001
                        assert frame["source_pts"] == expected_pts
                        assert _read_ordinal(encoder, output / frame["file"]) == ordinal

                draft = json.loads((output / "shotplan-draft.json").read_bytes())
                plan_id = str(uuid4())
                path = f"{ROOT}/documents/plan/{plan_id}"
                preview = account.post(f"{ROOT}/preview", headers=UI, json=draft)
                assert preview.status_code == 200, preview.text
                saved = account.put(f"{ROOT}/plans/{plan_id}?expected=0", headers=UI, json=draft)
                assert saved.status_code == 200, saved.text
                assert account.get(f"{path}?version=1").json() == saved.json()
                draft["shots"][1]["action"] = "Open the comparison panel"
                edited = account.put(f"{ROOT}/plans/{plan_id}?expected=1", headers=UI, json=draft)
                assert edited.status_code == 200, edited.text
                assert account.get(f"{path}?version=1").json() == saved.json()
                assert account.get(f"{path}?version=2").json() == edited.json()
                edited_shot = edited.json()["payload"]["document"]["plan"]["shots"][1]
                assert edited_shot["scene_id"] == scenes[1]["scene_id"]
                assert edited_shot["action"] == draft["shots"][1]["action"]
    finally:
        engine.dispose()
