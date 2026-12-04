"""Read-only, full-reference video quality measurement for aligned Factory encodes."""
import hashlib
import json
import math
import tempfile
from fractions import Fraction
from pathlib import Path

from factory.backend.core import ffmpeg
from factory.backend.core.atomic import sha256_file


MODEL_SHA256 = "5950d61fa1f861bd45d8149d80539ed9f3376cfc2495b8f0fa8e9f57cb131ee3"
FORMAT = ("width", "height", "pix_fmt", "sample_aspect_ratio", "color_range", "color_space",
          "color_transfer", "color_primaries")


def _checked(exe, args, cwd=None):
    result = ffmpeg.run(exe, args, cwd=cwd, timeout=3600)
    if not result.ok:
        raise ValueError(f"{exe.name} failed ({result.returncode}): {result.stderr.strip()[-600:]}")
    return result.stdout


def _video_info(probe):
    if not probe.get("streams") or not probe.get("frames"):
        raise ValueError("No decodable first video stream")
    stream = probe["streams"][0]
    layout = {key: stream.get(key) for key in FORMAT}
    layout["display_matrix"] = [s.get("displaymatrix") for s in stream.get("side_data_list", [])
                                if s.get("side_data_type") == "Display Matrix"]
    if layout["pix_fmt"] != "yuv420p" or layout["color_transfer"] != "bt709" or layout["color_space"] != "bt709":
        raise ValueError("This comparison supports tagged BT.709 SDR, 8-bit yuv420p video")
    unit = Fraction(stream["time_base"])
    frames = probe["frames"]
    if any("best_effort_timestamp" not in f for f in frames):
        raise ValueError("Missing video presentation timestamps")
    times = [int(f["best_effort_timestamp"]) * unit for f in frames]
    if any(b <= a for a, b in zip(times, times[1:])):
        raise ValueError("Video presentation timestamps must increase")
    durations = []
    for i, frame in enumerate(frames):
        ticks = frame.get("duration") or frame.get("pkt_duration")
        if ticks is not None and int(ticks) > 0:
            durations.append(int(ticks) * unit)
        elif i + 1 < len(times):
            durations.append(times[i + 1] - times[i])
        else:
            raise ValueError("Missing final video frame duration")
    return layout, times, durations


def _inspect(tools, path):
    fields = ("stream=" + ",".join((*FORMAT, "time_base")) + ":stream_side_data=side_data_type,displaymatrix"
              ":frame=best_effort_timestamp,duration,pkt_duration")
    return _video_info(json.loads(_checked(tools.ffprobe, [
        "-v", "error", "-protocol_whitelist", "file", "-select_streams", "v:0", "-show_entries", fields,
        "-of", "json", str(path)])))


def compare(tools, reference, candidate, model):
    reference, candidate, model = (Path(p).resolve(strict=True) for p in (reference, candidate, model))
    if not all(p.is_file() for p in (reference, candidate, model)):
        raise ValueError("Expected local reference, candidate and model files")
    data = model.read_bytes()
    if hashlib.sha256(data).hexdigest() != MODEL_SHA256:
        raise ValueError("Expected the pinned Netflix vmaf_v0.6.1.json model")
    files = {path: path.stat() for path in (reference, candidate)}
    original = _inspect(tools, reference)
    if reference != candidate and _inspect(tools, candidate) != original:
        raise ValueError("Video geometry, color tags, frame timestamps and end time must match")
    layout, times, durations = original
    with tempfile.TemporaryDirectory(prefix="factory-vmaf-") as work:
        root = Path(work)
        (root / "model.json").write_bytes(data)
        # libvmaf expects distorted video first. All filter paths are fixed, local names.
        score = "[0:v:0][1:v:0]libvmaf=model=path=model.json:log_fmt=json:log_path=scores.json:n_threads=4"
        _checked(tools.ffmpeg, ["-v", "error", "-nostdin", "-noautorotate", "-protocol_whitelist", "file",
                                "-i", str(candidate), "-noautorotate", "-protocol_whitelist", "file",
                                "-i", str(reference), "-filter_complex", score, "-an", "-f", "null", "-"], root)
        log = json.loads((root / "scores.json").read_text(encoding="utf-8"))
    frames = log["frames"]
    if len(frames) != len(times) or any(row["frameNum"] != i for i, row in enumerate(frames)):
        raise ValueError("Expected one VMAF score per aligned video frame")
    scores = [row["metrics"]["vmaf"] for row in frames]
    if not all(math.isfinite(value) for value in scores):
        raise ValueError("Invalid VMAF frame score")
    worst = scores.index(min(scores))
    digests = {p: sha256_file(p) for p in files}
    for path, before in files.items():
        after = path.stat()
        if (before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns):
            raise ValueError("An input changed during comparison")
    return {"reference_sha256": digests[reference], "candidate_sha256": digests[candidate],
            "model_sha256": MODEL_SHA256, "libvmaf": log["version"], "video": layout,
            "frames": len(times), "duration_s": float(times[-1] + durations[-1] - times[0]),
            "mean_vmaf": sum(scores) / len(scores),
            "worst_frame": worst, "worst_pts_s": float(times[worst]), "worst_vmaf": scores[worst]}
