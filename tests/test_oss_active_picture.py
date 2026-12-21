"""Geometry checks without FFmpeg. See acceptance_active_picture for real media."""
import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "kd_active_picture", Path(__file__).parents[1] / "tools/oss-probes/active_picture.py")
plate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plate)


@pytest.mark.parametrize("factor", (2, 4))
def test_scale_before_pad_preserves_the_original_sampling_grid(factor):
    assert plate.placement(480, 270, factor) == (480 * factor, 270 * factor, 0, 292 * factor)
    # Recentring after upscaling would move these two plates.
    assert plate.placement(480, 272, factor).y == 290 * factor
    assert plate.placement(278, 854, factor).x == 100 * factor
    assert plate.placement(480, 854, factor) == (480 * factor, 854 * factor, 0, 0)
    assert ",pad=" not in plate.picture_filter(480, 854, factor)
    assert plate.picture_filter(480, 270, factor).split(",") == [
        f"scale={480*factor}:{270*factor}:flags=lanczos:{plate.COLOR}",
        f"pad={480*factor}:{854*factor}:0:{292*factor}:color=black"]


@pytest.mark.parametrize("args", [(482, 270, 2), (478, 270, 2), (480, 856, 2), (479, 854, 4),
                                  (480, 269, 2), (480, -2, 2), (480, 0, 2), (480, 270, 3),
                                  (480, 270, True), (480, 270, 2.0), ("480", 270, 2)])
def test_no_guessing_or_arbitrary_filter_values(args):
    with pytest.raises(ValueError):
        plate.picture_filter(*args)


def test_black_matte_does_not_bleed_into_the_active_plate(migrated, tmp_path):
    from factory.backend.core import ffmpeg
    from test_pipeline_prepare import tools_or_skip

    tools = tools_or_skip(migrated)

    def column(label, graph):
        # The source edge is known, including the 290/292 asymmetric matte.
        path = tmp_path / (label + ".raw")
        result = ffmpeg.run(tools.ffmpeg, [
            "-nostdin", "-v", "error", "-n", "-f", "lavfi", "-i", "color=white:s=480x272:r=24:d=1",
            "-filter_threads", "1", "-vf", graph + ",format=yuv420p,extractplanes=y,crop=1:1708:480:0",
            "-frames:v", "1", "-threads", "1", "-f", "rawvideo", path.name], cwd=tmp_path, timeout=20)
        assert result.ok, result.stderr[:650]
        return path.read_bytes()

    after = column("picture", plate.picture_filter(480, 272, 2))
    before = column("canvas", f"pad=480:854:0:290,scale=960:1708:flags=lanczos:{plate.COLOR}")
    assert after == bytes([16])*580 + bytes([235])*544 + bytes([16])*584
    assert before[580] < after[580] and before[1123] < after[1123]


@pytest.mark.parametrize("height,top,projected", [
    (200, 326, (1080, 450, 0, 733)),
    (200, 328, (1080, 450, 0, 737)),
    (270, 292, (1080, 608, 0, 656)),
    (270, 290, (1080, 607, 0, 652)),
    (854, 0, (1080, 1920, 0, 0)),
])
def test_map_both_saved_edges(height, top, projected):
    rect = plate.Layout(480, height, 0, top)
    assert plate.project_1080(rect) == projected
    graph = plate.anchored_1080_filter(rect)
    assert ("pad=" in graph) == (height != 854)
    assert ("yuv422p" in graph) == bool((projected[1] | projected[3]) & 1)
    assert graph.endswith("setsar=1")


@pytest.mark.parametrize("rect", [None, (480, 200, 0, 326), plate.Layout(480, 200, 0, 327),
                                  plate.Layout(480, 200, 0, 656), plate.Layout(480, 0, 0, 0),
                                  plate.Layout(480, 200, 0, -2), plate.Layout(480, 200, 2, 0),
                                  plate.Layout(478, 270, 0, 292), plate.Layout(480, 201, 0, 326),
                                  plate.Layout(480, 200, 0, False), plate.Layout(480, 200, 0, "0")])
def test_reject_unknown_or_unfitted_source(rect):
    with pytest.raises(ValueError):
        plate.anchored_1080_filter(rect)


@pytest.mark.parametrize("height,y,first,end", [(200, 326, 733, 1183), (270, 292, 656, 1264),
                                              (270, 290, 652, 1259)])
def test_exact_luma_rows_after_return_to_420(migrated, tmp_path, height, y, first, end):
    from factory.backend.core import ffmpeg
    from test_pipeline_prepare import tools_or_skip

    tools = tools_or_skip(migrated)
    graph = plate.anchored_1080_filter(plate.Layout(480, height, 0, y))
    result = ffmpeg.run(tools.ffmpeg, [
        "-nostdin", "-v", "error", "-n", "-f", "lavfi", "-i", f"color=white:s=480x{height}:r=1:d=1",
        "-filter_threads", "1", "-vf", graph + ",format=yuv420p,extractplanes=y,crop=1:1920:540:0",
        "-frames:v", "1", "-threads", "1", "-f", "rawvideo", "rows.raw"], cwd=tmp_path, timeout=20)
    assert result.ok, result.stderr[:650]
    rows = (tmp_path / "rows.raw").read_bytes()
    assert rows == bytes([16]) * first + bytes([235]) * (end - first) + bytes([16]) * (1920 - end)


def test_single_mixed_chroma_row_at_an_odd_boundary(migrated, tmp_path):
    from factory.backend.core import ffmpeg
    from test_pipeline_prepare import tools_or_skip

    tools = tools_or_skip(migrated)
    graph = plate.anchored_1080_filter(plate.Layout(480, 200, 0, 326))
    result = ffmpeg.run(tools.ffmpeg, [
        "-nostdin", "-v", "error", "-n", "-f", "lavfi", "-i", "color=red:s=480x200:r=1:d=1",
        "-filter_threads", "1", "-vf", graph + ",extractplanes=v,crop=1:960:270:0",
        "-frames:v", "1", "-threads", "1", "-f", "rawvideo", "chroma.raw"], cwd=tmp_path, timeout=20)
    assert result.ok, result.stderr[:650]
    rows = (tmp_path / "chroma.raw").read_bytes()
    red = rows[480]
    assert red > 200
    assert rows[:366] == bytes([128]) * 366 and rows[592:] == bytes([128]) * 368
    assert rows[367:591] == bytes([red]) * 224
    for i in (366, 591):
        assert abs(2 * rows[i] - (128 + red)) <= 2
