"""Clock controls for nonzero S2 cuts. Synthetic pictures, tone and timed words."""

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from selection_helpers import build_doc, make_view
from test_pipeline_prepare import tools_or_skip

from factory.backend.core import ffmpeg as ff
from factory.backend.pipeline.prepare import media_info_from_probe
from factory.backend.review import captions, master, pause_cuts
from factory.backend.settings import Settings


@pytest.mark.parametrize(("rate", "framing"), [
    ("12", "CENTER"), ("30000/1001", "FIT_BLUR"), ("24000/1001", "GENERAL_SHOT"),
])
def test_cut_keeps_picture_change_tone_and_burned_cue_on_the_original_clock(tmp_path, rate, framing):
    tools = tools_or_skip(Settings())
    src, out = tmp_path / "input.mp4", tmp_path / "master.mp4"
    # The first picture after .140 s rounds to tick one. The grey step at
    # .500 s must stay on tick 11. A global PTS reset would advance it.
    source = ff.run(tools.ffmpeg, [
        "-v", "error", "-f", "lavfi", "-i", f"color=black:s=160x240:r={rate}:d=1.5,"
        "drawbox=color=gray:t=fill:enable='gte(t,0.5)'",
        "-f", "lavfi", "-i", "aevalsrc='if(between(t,0.34,0.74),0.15*sin(2*PI*600*t),0)':s=48000:d=1.5",
        "-c:v", "libx264", "-threads", "1", "-c:a", "aac", str(src)], timeout=30)
    assert source.ok, source.stderr
    view = make_view(build_doc([(0.34, "Пуск")], word_ms=400))
    frozen = captions.enabled(4)
    rng = {"first_word": 0, "last_word": 0, "start_us": 140_000, "end_us": 1_140_000}
    captions.stage_files(tmp_path, frozen["style"], view, rng)
    assert "00:00:00,200 --> 00:00:00,600" in captions.subrip(frozen, view, rng)
    args = master.render_args(src, out, start_us=rng["start_us"], end_us=rng["end_us"], framing_policy=framing,
                              video_index=0, audio_index=1, color=master.SourceColor("smpte170m", "limited", {}),
                              burn_captions=True, video_offset_us=0)
    made = ff.run(tools.ffmpeg, args, cwd=tmp_path, timeout=60)
    assert made.ok and captions.selected_face(made.stderr), made.stderr
    info = ff.run(tools.ffprobe, master.probe_args(out), timeout=30)
    assert info.ok, info.stderr
    video, audio = json.loads(info.stdout)["streams"]
    assert int(video["start_pts"]) == int(audio["start_pts"]) == 0
    assert int(video["nb_frames"]) == 30
    assert float(video["duration"]) == 1
    assert abs(float(audio["duration"]) - 1) < 0.002
    # Inspect the encoded master, including the actual ASS pixels.
    decoded = ff.run(tools.ffmpeg, [
        "-nostdin", "-i", str(out), "-vf", "signalstats,metadata=print:file=-",
        "-af", "silencedetect=n=-35dB:d=0.1", "-f", "null", "-"], timeout=45)
    assert decoded.ok, decoded.stderr

    def ticks(name, threshold):
        values = re.findall(rf"lavfi.signalstats.{name}=([\d.]+)", decoded.stdout)
        assert len(values) == 30
        return [i for i, v in enumerate(values) if float(v) > threshold]

    assert ticks("YAVG", 60) == list(range(11, 30))
    assert ticks("YMAX", 180) == list(range(6, 18))
    edges = [float(t) for t in re.findall(r"silence_(?:start|end): ([\d.]+)", decoded.stderr)]
    assert edges[1:3] == pytest.approx([0.2, 0.6], abs=0.002)


def test_cut_preserves_intentional_delay_and_does_not_change_other_graphs():
    tools = tools_or_skip(Settings())

    def graph(start, cuts=()):
        args = master.render_args(Path("a"), Path("b"), start_us=start, end_us=2_000_000, framing_policy="CENTER",
                                  video_index=0, audio_index=1, color=master.SourceColor("bt709", "limited", {}),
                                  timeline=pause_cuts.Timeline(cuts), video_offset_us=0)
        return args[args.index("-filter_complex") + 1]

    assert "setpts" not in graph(0) and "trim=" not in graph(0)
    pause = graph(100_000, ((8, 12),))
    assert "fps=30:start_time=0" in pause and "trim=end_pts" not in pause
    for gap in (0, 1, 2, 15):
        result = ff.run(tools.ffmpeg, [
            "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=64x64:r=30:d=0.2,setpts=PTS+{gap}",
            "-copyts", "-filter_complex", graph(100_000), "-map", "[v]", "-fps_mode", "passthrough",
            "-f", "framemd5", "-"], timeout=30)
        assert result.ok, result.stderr
        pts = [int(line.split(",")[2]) for line in result.stdout.splitlines() if not line.startswith("#")]
        assert pts == list(range(0 if gap == 1 else gap, gap + 6))


def test_real_one_tick_track_delay_survives_a_cut_before_the_first_picture(tmp_path):
    tools = tools_or_skip(Settings())
    src, out = tmp_path / "late.mp4", tmp_path / "cut.mp4"
    made = ff.run(tools.ffmpeg, [
        "-v", "error", "-f", "lavfi", "-i", "color=blue:s=160x240:r=30:d=1.5",
        "-f", "lavfi", "-i", "sine=frequency=600:sample_rate=48000:duration=1.5",
        "-vf", "setpts=PTS+1", "-fps_mode", "passthrough", "-c:v", "libx264",
        "-threads", "1", "-c:a", "aac", str(src)], timeout=30)
    assert made.ok, made.stderr
    probe = json.loads(ff.run(tools.ffprobe, master.probe_args(src), timeout=30).stdout)
    info = media_info_from_probe(probe)
    facts = master.source_facts(info)
    assert facts.video_offset_us == pytest.approx(33_333, abs=1_000)
    args = master.render_args(src, out, start_us=1_000, end_us=1_001_000, framing_policy="CENTER",
                              video_index=facts.video_index, audio_index=facts.audio_index,
                              color=master.source_color(probe["streams"][0]), video_offset_us=facts.video_offset_us)
    rendered = ff.run(tools.ffmpeg, args, timeout=60)
    assert rendered.ok, rendered.stderr
    video, audio = json.loads(ff.run(tools.ffprobe, master.probe_args(out), timeout=30).stdout)["streams"]
    assert float(video["start_time"]) == pytest.approx(1/30, abs=0.001)
    assert int(audio["start_pts"]) == 0


def test_clock_identity_requires_a_proven_video_start_before_the_cut():
    selected = {"codec_type": "video", "index": 2, "start_time_us": 4_033_333}
    info = {"duration_us": 3_000_000, "video_stream_index": 2, "audio_stream_index": 1,
            "source_origin_us": 4_000_000, "video_offset_us": 33_333, "streams": [selected]}
    rt = SimpleNamespace(ffmpeg=SimpleNamespace(sha256="f"*64), ffprobe=SimpleNamespace(sha256="p"*64))

    def uses_clock(start, **changes):
        payload = {"range": {"start_us": start, "end_us": 2_000_000},
                   "source": {"sha256": "s"*64}, "captions": {"enabled": False}}
        params, _ = master.identity(payload, "e"*64, {**info, **changes}, "item", rt)
        return "clip_clock_algo" in params

    assert not uses_clock(1_000) and not uses_clock(33_333)
    assert uses_clock(140_000)
    assert not uses_clock(140_000, streams=[])
    assert not uses_clock(140_000, streams=[selected, selected])
    assert not uses_clock(140_000, streams=[{**selected, "index": 0}])
    assert not uses_clock(140_000, streams=[{**selected, "start_time_us": None}], video_offset_us=0)
    assert not uses_clock(140_000, video_offset_us=0)


@pytest.mark.parametrize("bad", [
    {"range": {}}, {"range": {"start_us": None, "end_us": 2_000_000}},
    {"pause_cuts": {"algo": "unknown", "cuts": []}},
])
def test_invalid_saved_timing_is_unavailable_for_render_and_approval(bad):
    rt = SimpleNamespace(ffmpeg=SimpleNamespace(sha256="f"*64), ffprobe=SimpleNamespace(sha256="p"*64))
    payload = {"range": {"start_us": 1_000, "end_us": 2_000_000}, "captions": {"enabled": False}, **bad}
    info = {"duration_us": 3_000_000, "video_stream_index": 0, "audio_stream_index": 1}
    with pytest.raises(master.MasterFailed) as err:
        master.identity(payload, "e"*64, info, "item", rt)
    assert err.value.code == master.RENDER_INPUT_INVALID
    params = {"edit_payload_sha256": "e"*64, "clip_clock_algo": master.CLIP_CLOCK_ALGO}
    version = {"payload": payload, "payload_sha256": "e"*64}
    assert master.approval_mismatch({"producer": {"params": params}}, version) == "the edit contains invalid timing"
