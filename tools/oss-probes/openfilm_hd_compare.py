"""Compare OpenFilm NVENC with Factory's Review video encoder on fixed HD frames."""

import argparse
import hashlib
import json
import os
import statistics
import subprocess
import time
from pathlib import Path

from factory.backend.database.base import make_engine
from factory.backend.review.master import FPS, OUTPUT_COLOR, PROFILE, TAG, convert_options, source_color
from factory.backend.settings import Settings
from factory.backend.workers.probe_child import gpu_slot
from vmaf_encode_control import timeline


OPENFILM_BLOB = "aa28d524231ce103636031d7a11e1e988b3babee"
VMAF_BLOB = "af0f78f261ff5c70b17a7577fdb73118444d5bcf"
SECONDS = 8
MATCH_TOLERANCE = 0.05


def git_blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(args, cwd, *, env=None, timeout=180):
    result = subprocess.run(args, cwd=cwd, env=env, timeout=timeout, capture_output=True, text=True, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"Process failed with status {result.returncode}")
    return result.stdout


def json_probe(ffprobe, path, *args):
    return json.loads(run([ffprobe, "-v", "error", "-select_streams", "v:0", *args, "-of", "json", path], path.parent))


def ffmpeg_run(ffmpeg, work, *args):
    return run([ffmpeg, "-hide_banner", "-nostdin", "-v", "error", *args], work)


def prepare(ffmpeg, ffprobe, source, work):
    [original] = json_probe(ffprobe, source, "-show_streams")["streams"]
    dimensions = original["width"], original["height"]
    if dimensions not in ((1920, 1080), (1080, 1920)):
        raise ValueError(f"{source.name} needs native Full HD dimensions")
    reference = work / "reference.nut"
    filters = f"scale={convert_options(source_color(original))},fps={FPS},setsar=1,format=yuv420p,{TAG}"
    ffmpeg_run(ffmpeg, work, "-n", "-threads", "4", "-i", source, "-map", "0:v:0", "-an",
               "-vf", filters, "-frames:v", str(SECONDS * FPS), "-c:v", "ffv1", "-threads", "4", reference)
    _, pts = timeline(ffprobe, reference, work)
    if len(pts) != SECONDS * FPS:
        raise ValueError(f"{source.name} needs {SECONDS} complete seconds of video")
    return reference, dimensions, pts


def options(module, ffmpeg, *, chip=None, rate=None, quality=None):
    # Import the verified upstream module only. FFmpeg tests use this process's tool path.
    code = """
import {pathToFileURL} from 'node:url';
const [file, command, rate, quality, gop] = process.argv.slice(1);
const original = await import(pathToFileURL(file));
if (command === 'probe') {
  const chip = await original.hardwareEncoder('h264', await original.encoders());
  console.log(JSON.stringify({chip, high: chip && await original.holdsQuality(chip)}));
} else {
  console.log(JSON.stringify(original.chipDelivery(command, Number(rate), {
    gop: Number(gop), quality: quality || undefined
  }).video));
}
"""
    env = {**os.environ, "PATH": str(ffmpeg.parent) + os.pathsep + os.environ.get("PATH", "")}
    argv = ["node", "--input-type=module", "-e", code, str(module), chip or "probe", str(rate or 0),
            quality or "", str(PROFILE["gop"])]
    return json.loads(run(argv, module.parent, env=env, timeout=55))


def encode(ffmpeg, ffprobe, reference, mode, flags):
    work = reference.parent
    movie = work / f"{mode}.mp4"
    before = time.monotonic()
    ffmpeg_run(ffmpeg, work, "-n", "-threads", "4", "-i", reference, "-map", "0:v:0", "-an",
               "-vf", TAG, *flags, "-pix_fmt", PROFILE["pix_fmt"], "-profile:v", PROFILE["profile"],
               "-colorspace", OUTPUT_COLOR["color_space"], "-color_primaries", OUTPUT_COLOR["color_primaries"],
               "-color_trc", OUTPUT_COLOR["color_transfer"], "-color_range", OUTPUT_COLOR["color_range"],
               "-map_metadata", "-1", "-map_chapters", "-1", "-fflags", "+bitexact", "-flags:v", "+bitexact",
               "-movflags", "+faststart", movie)
    elapsed = time.monotonic() - before
    packets = json_probe(ffprobe, movie, "-show_packets", "-show_entries", "packet=size")["packets"]
    payload_bytes = sum(int(packet["size"]) for packet in packets)
    return {"file": movie.name, "args": flags, "seconds": round(elapsed, 4), "video_bytes": payload_bytes,
            "video_bps": payload_bytes * 8 // SECONDS, "file_bytes": movie.stat().st_size, "sha256": sha256(movie)}


def fit_rate(ffmpeg, ffprobe, reference, module, chip, target):
    attempts = []
    rate = target
    for index in range(1, 7):
        trial = encode(ffmpeg, ffprobe, reference, f"nvenc-calibrate-{index}",
                       options(module, ffmpeg, chip=chip, rate=rate))
        gap = (trial["video_bps"] - target) / target
        attempts.append({"nominal_bps": rate, "actual_bps": trial["video_bps"], "fractional_gap": round(gap, 6)})
        if abs(gap) <= MATCH_TOLERANCE:
            break
        adjusted = round(rate * target / trial["video_bps"])
        rate = max(target // 4, min(adjusted, 4 * target))
        if any(previous["nominal_bps"] == rate for previous in attempts):
            break
    return min(attempts, key=lambda attempt: abs(attempt["fractional_gap"])), attempts


def score(ffmpeg, ffprobe, reference, record, dimensions, pts):
    work = reference.parent
    movie = work / record["file"]
    video, encoded_pts = timeline(ffprobe, movie, work)
    if (video["width"], video["height"]) != dimensions or video["pix_fmt"] != PROFILE["pix_fmt"]:
        raise ValueError(f"{movie.name} changed the expected frame format")
    if video.get("color_space") != OUTPUT_COLOR["color_space"] or video.get("color_range") != OUTPUT_COLOR["color_range"]:
        raise ValueError(f"{movie.name} changed the expected color tags")
    if encoded_pts != pts:
        raise ValueError(f"{movie.name} has different frame presentation times")
    log_name = movie.stem + ".vmaf.json"
    graph = ("[0:v:0][1:v:0]libvmaf=model=path=metric-model.json:"
             f"log_path={log_name}:log_fmt=json:n_threads=4:feature=name=float_ssim")
    ffmpeg_run(ffmpeg, work, "-threads", "4", "-i", movie, "-threads", "4", "-i", reference,
               "-filter_complex", graph, "-an", "-f", "null", "-")
    data = json.loads((work / log_name).read_text(encoding="utf-8"))
    if [frame["frameNum"] for frame in data["frames"]] != list(range(len(pts))):
        raise ValueError(f"{movie.name} did not score every frame")
    values = [frame["metrics"]["vmaf"] for frame in data["frames"]]
    return {"vmaf_mean": round(statistics.fmean(values), 4), "vmaf_p05": round(sorted(values)[len(values) // 20], 4),
            "vmaf_min": round(min(values), 4), "worst_frame": values.index(min(values)),
            "ssim_mean": round(data["pooled_metrics"]["float_ssim"]["mean"], 6), "libvmaf": data["version"]}


def measure_hardware(ffmpeg, ffprobe, module, reference, target, settings, engine):
    with gpu_slot(settings, engine, 600) as held:
        if not held:
            return None
        hardware = options(module, ffmpeg)
        chip = hardware["chip"]
        if chip != "h264_nvenc":
            return hardware
        best, calibration = fit_rate(ffmpeg, ffprobe, reference, module, chip, target)
        matched_flags = options(module, ffmpeg, chip=chip, rate=best["nominal_bps"])
        matched = [encode(ffmpeg, ffprobe, reference, f"openfilm-nvenc-{i}", matched_flags)
                   for i in range(1, 4)]
        rate_gap = abs(statistics.median(item["video_bps"] for item in matched) - target) / target
        hardware.update(records=matched, calibration=calibration, matched=rate_gap <= MATCH_TOLERANCE,
                        fractional_gap=round(rate_gap, 6),
                        repeated_bytes_identical=len({item["sha256"] for item in matched}) == 1)
        if hardware["high"]:
            high_flags = options(module, ffmpeg, chip=chip, rate=target, quality="high")
            hardware["cq18"] = encode(ffmpeg, ffprobe, reference, "openfilm-cq18", high_flags)
        return hardware


def score_hardware(ffmpeg, ffprobe, reference, hardware, dimensions, pts):
    if not hardware or "records" not in hardware:
        return
    records = [hardware["records"][0]]
    if "cq18" in hardware:
        records.append(hardware["cq18"])
    for record in records:
        record.update(score(ffmpeg, ffprobe, reference, record, dimensions, pts))


def compare(ffmpeg, ffprobe, module, model, source, work, settings, engine):
    work.mkdir()
    (work / "metric-model.json").write_bytes(model)
    reference, dimensions, pts = prepare(ffmpeg, ffprobe, source, work)
    x264 = ["-c:v", PROFILE["video_codec"], "-preset", PROFILE["preset"], "-crf", str(PROFILE["crf"]),
            "-g", str(PROFILE["gop"]), "-threads", str(PROFILE["threads"])]
    baseline = [encode(ffmpeg, ffprobe, reference, f"factory-x264-{i}", x264) for i in range(1, 4)]
    hardware = measure_hardware(ffmpeg, ffprobe, module, reference, baseline[0]["video_bps"], settings, engine)
    baseline[0].update(score(ffmpeg, ffprobe, reference, baseline[0], dimensions, pts))
    score_hardware(ffmpeg, ffprobe, reference, hardware, dimensions, pts)
    return {"source_name": source.name, "source_sha256": sha256(source), "reference_sha256": sha256(reference),
            "dimensions": dimensions, "frames": len(pts), "first_pts": pts[0], "last_pts": pts[-1],
            "factory": baseline, "factory_repeated_bytes_identical": len({item["sha256"] for item in baseline}) == 1,
            "openfilm": hardware}


def resume_hardware(ffmpeg, ffprobe, module, source, work, case, settings, engine):
    reference = work / "reference.nut"
    if (source.name, sha256(source), sha256(reference)) != (
            case["source_name"], case["source_sha256"], case["reference_sha256"]):
        raise ValueError(f"{source.name} or its prepared reference changed")
    if case["openfilm"] is not None:
        return
    baseline = case["factory"][0]
    if sha256(work / baseline["file"]) != baseline["sha256"]:
        raise ValueError(f"{source.name} has a different CPU control file")
    hardware = measure_hardware(ffmpeg, ffprobe, module, reference, baseline["video_bps"], settings, engine)
    if hardware:
        _, pts = timeline(ffprobe, reference, work)
        score_hardware(ffmpeg, ffprobe, reference, hardware, tuple(case["dimensions"]), pts)
        case["openfilm"] = hardware


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("ffmpeg", "openfilm", "model", "output", "gpu-data"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--resume", action="store_true", help="retry GPU availability for previously measured CPU cases")
    parser.add_argument("sources", type=Path, nargs="+")
    args = parser.parse_args()
    ffmpeg, module, model_path = (path.resolve(strict=True) for path in (args.ffmpeg, args.openfilm, args.model))
    ffprobe = ffmpeg.with_name("ffprobe" + ffmpeg.suffix)
    model = model_path.read_bytes()
    if git_blob(module.read_bytes()) != OPENFILM_BLOB or git_blob(model) != VMAF_BLOB:
        parser.error("Pass the exact OpenFilm encoder module and the pinned VMAF model")
    output = args.output.resolve()
    if not args.resume:
        output.mkdir()
    result = {"factory_head": run(["git", "rev-parse", "HEAD"], Path.cwd()).strip(),
              "ffmpeg": run([ffmpeg, "-version"], output).splitlines()[0], "ffmpeg_sha256": sha256(ffmpeg),
              "openfilm_blob": OPENFILM_BLOB, "vmaf_model_blob": VMAF_BLOB, "seconds": SECONDS, "fps": FPS,
              "match_tolerance": MATCH_TOLERANCE, "cases": []}
    receipt = output / "receipt.json"
    if args.resume:
        existing = json.loads(receipt.read_bytes())
        if len(existing["cases"]) != len(args.sources) or any(
                existing[key] != value for key, value in result.items() if key != "cases"):
            parser.error("Resume requires the same sources, benchmark settings and encoder builds")
        result = existing
    settings = Settings(data_dir=args.gpu_data.resolve())
    engine = make_engine(settings.db_url)
    try:
        for index, source in enumerate(args.sources, start=1):
            work = output / f"case-{index}"
            if args.resume:
                case = result["cases"][index - 1]
                resume_hardware(ffmpeg, ffprobe, module, source.resolve(strict=True), work, case, settings, engine)
            else:
                case = compare(ffmpeg, ffprobe, module, model, source.resolve(strict=True), work, settings, engine)
                result["cases"].append(case)
            pending = receipt.with_suffix(".tmp")
            pending.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            pending.replace(receipt)
            print(case["source_name"], case["openfilm"] and case["openfilm"].get("matched"), flush=True)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
