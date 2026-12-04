"""Compare a retained master with itself and a deliberately softened encode."""
import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path


def run(args, cwd):
    return subprocess.run(args, cwd=cwd, check=True, stdout=subprocess.PIPE, text=True).stdout


def timeline(ffprobe, media, cwd):
    data = json.loads(run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                           "stream=width,height,pix_fmt,color_space,color_range:frame=best_effort_timestamp_time",
                           "-of", "json", media], cwd))
    return data["streams"][0], [f["best_effort_timestamp_time"] for f in data["frames"]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("ffmpeg", "ffprobe", "reference", "model", "output"):
        parser.add_argument("--" + arg, required=True, type=Path)
    args = parser.parse_args()
    ffmpeg, ffprobe, reference, model = (p.resolve(strict=True) for p in
                                          (args.ffmpeg, args.ffprobe, args.reference, args.model))
    model_data = model.read_bytes()
    model_blob = hashlib.sha1(f"blob {len(model_data)}\0".encode() + model_data).hexdigest()
    if model_blob != "af0f78f261ff5c70b17a7577fdb73118444d5bcf":
        raise ValueError("Expected the pinned Netflix vmaf_v0.6.1.json")
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        shutil.copyfile(model, root / "model.json")
        control = root / "control.mp4"
        stream, pts = timeline(ffprobe, reference, root)
        width, height = stream["width"], stream["height"]
        filters = f"scale={width//4}:{height//4},scale={width}:{height}"
        run([ffmpeg, "-nostdin", "-v", "error", "-i", reference, "-map", "0:v:0", "-an",
             "-vf", filters, "-fps_mode", "passthrough", "-pix_fmt", stream["pix_fmt"],
             "-c:v", "libx264", "-crf", "42", "-preset", "veryfast", control], root)
        if timeline(ffprobe, control, root) != (stream, pts):
            raise ValueError("Control must have identical presentation times and video format")
        results = {}
        for name, test in (("identical", reference), ("softened_crf42", control)):
            before = time.monotonic()
            score_filter = ("[0:v:0][1:v:0]libvmaf=model=path=model.json:"
                            "log_path=scores.json:log_fmt=json:n_threads=4")
            run([ffmpeg, "-nostdin", "-v", "error", "-i", test, "-i", reference,
                 "-filter_complex", score_filter, "-an", "-f", "null", "-"], root)
            log = json.loads((root / "scores.json").read_text())
            if [f["frameNum"] for f in log["frames"]] != list(range(len(pts))):
                raise ValueError("Expected one score per reference frame")
            results[name] = {"libvmaf": log["version"], "frames": len(pts),
                             "elapsed_s": round(time.monotonic() - before, 3),
                             "vmaf": log["pooled_metrics"]["vmaf"]}
        if results["identical"]["vmaf"]["mean"] <= results["softened_crf42"]["vmaf"]["mean"]:
            raise ValueError("The degraded control did not score lower than the reference")
        with reference.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        receipt = {"reference_sha256": digest, "model_blob": model_blob, "stream": stream,
                   "first_pts_s": pts[0], "last_pts_s": pts[-1], "ffmpeg": run([ffmpeg,"-version"],root).splitlines()[0],
                   "results": results}
        args.output.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
