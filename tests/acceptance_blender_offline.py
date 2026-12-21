"""Explicit local Blender exercise. Never populated from an account, card or downloaded Skill."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from time import perf_counter

import pytest

from acceptance_reference_board import freeze, LABELS, COLORS, studio
from factory.backend.core import ffmpeg
from test_pipeline_prepare import media_settings, tools_or_skip

BINARY = "6670c69fbb562c0fd1fae1e35f5413a90781cdf7d44af151ee4c9c3b82a38174"


def direction(frozen):
    shot = frozen["payload"]["document"]["plan"]["shots"][1]
    return {"seconds": shot["duration"], "scene": shot["scene"], "action": shot["action"],
            "camera": shot["camera"], "objects": [[label, "#" + bytes(color).hex()]
                for label, color in zip(LABELS[:2], COLORS[:2], strict=True)]}


def markers(tools, guide, directory):
    import numpy as np
    raw = directory / "centers.rgb"
    probe = ffmpeg.run(tools.ffmpeg, ["-nostdin", "-v", "error", "-n", "-protocol_whitelist", "file",
        "-i", guide.name, "-vf", r"select=eq(n\,0)+eq(n\,40)+eq(n\,79)", "-fps_mode", "passthrough",
        "-pix_fmt", "rgb24", "-f", "rawvideo", raw.name], timeout=30, cwd=directory)
    assert probe.ok, probe.stderr
    samples = np.fromfile(raw, dtype=np.uint8).reshape((3, 640, 640, 3)).astype(int)
    coords = []
    for frame in samples:
        r, g, b = frame.transpose(2, 0, 1)
        masks = ((r > 110) & (r > g * 1.65) & (r > b * 1.5),
                 (b > 100) & (b > r * 2) & (b > g * 1.25))
        centers = []
        for mask in masks:
            y, x = np.where(mask)
            assert x.size > 2000 and 0 < x.min() <= x.max() < 639
            centers.append([round(float(x.mean()), 1), round(float(y.mean()), 1)])
        coords.append(centers)
    assert coords[0][0][0] < coords[1][0][0] < coords[2][0][0]
    assert coords[0][1][0] > coords[1][1][0] > coords[2][1][0]
    return coords


def test_blender_fixture(studio, migrated, tmp_path):
    exe = os.environ.get("KADRDECK_TEST_BLENDER")
    if not exe:
        pytest.skip("Explicit qualified Blender 5.3 executable required")
    if exe.startswith(("\\\\", "//")) or not Path(exe).is_absolute():
        pytest.fail("Use a local executable")
    binary = Path(exe)
    assert binary.name.lower() == "blender.exe" and binary.is_file() and not binary.is_symlink()
    assert sha256(binary.read_bytes()).hexdigest() == BINARY
    script = Path(__file__).parents[1] / "tools/oss-probes/previz_geometry.py"
    api, _ = studio
    key, _, _, frozen, _ = freeze(api)
    spec = direction(frozen)
    (tmp_path / "direction.json").write_text(json.dumps(spec), encoding="utf-8")
    tools = tools_or_skip(media_settings(migrated))
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
    for key_name in ("TEMP", "TMP", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
        env[key_name] = str(tmp_path)
    started = perf_counter()
    with (tmp_path / "render.log").open("xb") as log:
        done = subprocess.run([str(binary), "--background", "--factory-startup", "--offline-mode",
            "--disable-autoexec", "--threads", "4", "--python-exit-code", "1", "--python", str(script)],
            env=env, cwd=tmp_path, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, timeout=650)
    assert done.returncode == 0, (tmp_path / "render.log").read_bytes()[-950:]
    assert len(list(tmp_path.glob("frame*.png"))) == 80
    result = ffmpeg.run(tools.ffmpeg, ["-nostdin", "-v", "error", "-n", "-framerate", "16", "-i", "frame%03d.png",
        "-frames:v", "80", "-an", "-c:v", "libx264", "-threads", "2", "-crf", "18", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", "guide.mp4"], timeout=60, cwd=tmp_path)
    assert result.ok, result.stderr
    guide = tmp_path / "guide.mp4"
    assert 0 < guide.stat().st_size < 4 * 1024**2
    coords = markers(tools, guide, tmp_path)
    receipt = {"centers": coords,"direction": spec, "source_plan_id": key, "source_plan_sha256": frozen["payload"]["sha256"],
               "app": BINARY, "script": sha256(script.read_text(encoding="utf-8").encode()).hexdigest(),
               "elapsed": round(perf_counter()-started, 2), "bytes": guide.stat().st_size,
               "sha256": sha256(guide.read_bytes()).hexdigest()}
    (tmp_path / "guide.json").write_text(json.dumps(receipt), encoding="utf-8")
    print(receipt["sha256"], receipt["elapsed"])
