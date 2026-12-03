import hashlib
import json
from pathlib import Path

import pytest

from factory import cli
from factory.backend.core import ffmpeg
from factory.backend.review import encode_comparison


def _probe(*, unit="1/30", ticks=(0, 1, 2), duration=1, transfer="bt709"):
    return {"streams": [{"time_base": unit, "width": 1080, "height": 1920, "pix_fmt": "yuv420p",
                         "color_space": "bt709", "color_transfer": transfer}],
            "frames": [{"best_effort_timestamp": pts, "duration": duration} for pts in ticks]}


def test_presentation_clock_is_independent_of_container_timescale():
    first = encode_comparison._video_info(_probe())
    assert first == encode_comparison._video_info(_probe(unit="1/90", ticks=(0, 3, 6), duration=3))
    assert first != encode_comparison._video_info(_probe(duration=2))
    assert first != encode_comparison._video_info(_probe(ticks=(0, 2, 3)))
    different_hold = _probe()
    different_hold["frames"][1]["duration"] = 2
    assert first != encode_comparison._video_info(different_hold)
    with pytest.raises(ValueError, match="timestamps"):
        encode_comparison._video_info(_probe(ticks=(0, 1, 1)))
    with pytest.raises(ValueError, match="SDR"):
        encode_comparison._video_info(_probe(transfer="smpte2084"))


def test_cli_measures_only_aligned_encodes_in_private_scratch(tmp_path, monkeypatch, capsys):
    a, b, model = (tmp_path / name for name in ("source a.mp4", "candidate.mp4", "model.json"))
    for path in (a, b, model):
        path.write_bytes(path.name.encode())
    monkeypatch.setattr(encode_comparison, "MODEL_SHA256", hashlib.sha256(model.read_bytes()).hexdigest())
    tools = ffmpeg.FFmpegTools(Path("ffmpeg"), Path("ffprobe"))
    monkeypatch.setattr(ffmpeg, "locate", lambda _: tools)
    candidate = _probe()
    scored = []

    def run(exe, args, *, cwd, timeout):
        if exe == tools.ffprobe:
            return ffmpeg.RunResult(0, json.dumps(candidate if args[-1] == str(b) else _probe()), "")
        inputs = [args[i+1] for i, flag in enumerate(args) if flag == "-i"]
        assert inputs == [str(b), str(a)]
        assert cwd != tmp_path and (cwd / "model.json").read_bytes() == model.read_bytes()
        scored.append(cwd)
        frames = [{"frameNum": i, "metrics": {"vmaf": value}} for i, value in enumerate((98, 40, 96))]
        (cwd / "scores.json").write_text(json.dumps({"version": "fixture", "frames": frames}))
        return ffmpeg.RunResult(0, "", "")

    monkeypatch.setattr(ffmpeg, "run", run)
    command = ["compare-encodes", str(a), str(b), "--model", str(model)]
    assert cli.main(command) == 0
    result = json.loads(capsys.readouterr().out)
    assert (result["frames"], result["worst_frame"], result["worst_vmaf"], result["mean_vmaf"]) == (3, 1, 40, 78)
    assert result["candidate_sha256"] == hashlib.sha256(b.read_bytes()).hexdigest()
    assert len(scored) == 1 and not scored[0].exists()
    candidate["frames"].pop()
    assert cli.main(command) == 1 and len(scored) == 1
    assert "must match" in capsys.readouterr().err
    model.write_bytes(b"other model")
    assert cli.main(command) == 1 and len(scored) == 1
    assert "pinned" in capsys.readouterr().err
