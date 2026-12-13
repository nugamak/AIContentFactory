import json
from hashlib import sha256

import pytest

from factory import cli
from factory.backend.core import ffmpeg
from factory.backend.creative import edit_timeline


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "Перенос монтажа"
    (root / "media").mkdir(parents=True)
    files = {}
    for name in ("shot-01.mp4", "shot-02.mp4", "narration.wav"):
        key = f"media/{name}"
        (root / key).write_bytes(name.encode())
        files[key] = sha256(name.encode()).hexdigest()
    (root / "factory-media.json").write_text(json.dumps({"schema": "factory.otio-media.v2", "files": files}))
    return root


@pytest.fixture
def probe(tmp_path, monkeypatch):
    tools = ffmpeg.FFmpegTools(tmp_path / "ffmpeg", tmp_path / "ffprobe")
    overrides = {}
    monkeypatch.setattr(ffmpeg, "locate", lambda _: tools)

    def run(exe, args):
        assert exe == tools.ffprobe
        assert args[args.index("-protocol_whitelist")+1] == "file"
        stream = {"width": 480, "height": 480, "avg_frame_rate": "24/1", "r_frame_rate": "24/1",
                  "sample_aspect_ratio": "1:1", "field_order": "progressive"}
        stream.update(overrides.get(args[-1], {}))
        return ffmpeg.RunResult(0, json.dumps({"streams": [stream]}), "")

    monkeypatch.setattr(ffmpeg, "run", run)
    return tools, overrides


def test_profile_cli_reports_source_and_rejects_hd_fallback(project, probe, tmp_path, capsys):
    tools, changes = probe
    cmd = ["check-timeline-profile", "--project", str(project)]
    assert cli.main(cmd) == 0
    assert "480x480 at 24 fps" in capsys.readouterr().out
    render = tmp_path / "export.mp4"
    render.write_bytes(b"untouched")
    changes[str(render.resolve())] = {"avg_frame_rate": "24000/1000"}
    cmd += ["--render", str(render)]
    assert cli.main(cmd) == 0
    assert "profile matches" in capsys.readouterr().out
    changes[str(render.resolve())] = {"width": 1920, "height": 1080}
    with pytest.raises(edit_timeline.ProfileMismatch) as mismatch:
        edit_timeline.check_timeline_profile(project, tools, render)
    assert mismatch.value.expected.startswith("480x480 at 24 fps")
    assert mismatch.value.actual.startswith("1920x1080 at 24 fps")
    assert cli.main(cmd) == 1
    error = capsys.readouterr().err
    assert "480x480" in error and "1920x1080" in error
    assert render.read_bytes() == b"untouched"


@pytest.mark.parametrize("difference", [
    {"avg_frame_rate": "24000/1001", "r_frame_rate": "24000/1001"},
    {"r_frame_rate": "25/1"}, {"avg_frame_rate": "0/0"}, {"field_order": "tt"},
    {"sample_aspect_ratio": "4:3"}, {"side_data_list": [{"rotation": 90}]},
])
def test_profile_rejects_inconsistent_or_unsupported_picture(project, probe, difference):
    tools, changes = probe
    changes[str((project / "media/shot-02.mp4").resolve())] = difference
    with pytest.raises(ValueError, match="single video profile|square-pixel"):
        edit_timeline.check_timeline_profile(project, tools)


def test_profile_verifies_before_probe(project, probe, monkeypatch):
    tools, _ = probe
    (project / "media/shot-02.mp4").write_bytes(b"changed")
    monkeypatch.setattr(ffmpeg, "run", lambda *_: pytest.fail("unverified input"))
    with pytest.raises(ValueError, match="differs from its manifest"):
        edit_timeline.check_timeline_profile(project, tools)
