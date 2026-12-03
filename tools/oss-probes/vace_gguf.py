"""Run a reference-conditioned VACE shot with the pinned local Q4_K transformer and UMT5 encoder."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from factory.backend.creative.vace_worker import FPS, FRAMES, local_path, network_offline


def load_pose_keyframes(directory, reference_sha256, frame_count, ffmpeg):
    from PIL import Image

    receipt = json.loads((directory / "receipt.json").read_bytes())
    movie = directory / "scene.mp4"
    if (receipt.get("schema") != "factory.beacon-authored-tilt.v1" or receipt["reference_sha256"] != reference_sha256
            or receipt["frames"] != frame_count or receipt["fps"] != FPS
            or hashlib.sha256(movie.read_bytes()).hexdigest() != receipt["mp4_sha256"]):
        raise ValueError("Expected the matched authored Beacon pose control")
    ffprobe = ffmpeg.with_name("ffprobe" + ffmpeg.suffix)
    streams = json.loads(subprocess.check_output(
        [ffprobe, "-v", "error", "-show_entries", "stream=codec_type,width,height,avg_frame_rate",
         "-of", "json", movie], timeout=30))["streams"]
    if len(streams) != 1 or streams[0] != {"codec_type": "video", "width": 256, "height": 256, "avg_frame_rate": f"{FPS}/1"}:
        raise ValueError("Unexpected pose control stream")
    pixels = subprocess.check_output([ffmpeg, "-v", "error", "-i", movie, "-map", "0:v:0", "-an", "-frames:v", str(frame_count + 1),
                                      "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], timeout=45)
    stride = 256 * 256 * 3
    if len(pixels) != frame_count * stride:
        raise ValueError("Unexpected decoded pose control size")
    indices = range(0, frame_count, (frame_count - 1) // 4)
    keyframes = {i: Image.frombytes("RGB", (256, 256), pixels[i * stride:(i + 1) * stride]) for i in indices}
    return keyframes, receipt["mp4_sha256"]


def run(args):
    network_offline()
    from PIL import Image
    from factory.backend.creative import vace_gguf

    args.store, args.image, args.output, args.ffmpeg = (
        local_path(path) for path in (args.store, args.image, args.output, args.ffmpeg)
    )
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    from factory.backend.creative.vace_worker import verify_gguf_store
    manifest_digest = verify_gguf_store(args.store)
    source = args.image.read_bytes()
    if hashlib.sha256(source).hexdigest() != args.image_sha256:
        raise ValueError("Reference image digest mismatch")
    with Image.open(io.BytesIO(source)) as original:
        image = original.convert("RGB")
    keyframes = None
    inputs = {}
    if args.pose_guides:
        keyframes, guide_sha = load_pose_keyframes(local_path(args.pose_guides), args.image_sha256, args.frames, args.ffmpeg)
        inputs = {"pose_guide_sha256": guide_sha, "constrained_frame_indices": sorted(keyframes)}
    frames, metrics = vace_gguf.generate(args.store, image, args.prompt, args.negative_prompt,
                                         args.seed, (256, 256), args.steps, args.frames, args.push_in,
                                         first_frame=args.first_frame, sequential_offload=args.sequential_offload,
                                         pose_keyframes=keyframes)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as temp:
        out = Path(temp) / "shot"
        out.mkdir()
        result = out / "scene.mp4"
        pixels = b"".join(frame.convert("RGB").tobytes() for frame in frames)
        subprocess.run([args.ffmpeg, "-v", "error", "-nostdin", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "256x256",
                        "-r", str(FPS), "-i", "pipe:0", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-crf", "17", "-movflags", "+faststart", str(result)], input=pixels, check=True, timeout=90)
        report = {"seed": args.seed, "steps": args.steps, "frames": args.frames, "fps": FPS, "dimensions": [256, 256],
                  "prompt": args.prompt, "negative_prompt": args.negative_prompt, "guidance_scale": 5.0,
                  "reference_sha256": args.image_sha256, "model_manifest_sha256": manifest_digest,
                  "raw_rgb_sha256": hashlib.sha256(pixels).hexdigest(), "mp4_sha256": hashlib.sha256(result.read_bytes()).hexdigest(),
                  **inputs, **metrics}
        (out / "receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        out.rename(args.output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store", type=Path)
    parser.add_argument("image", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--image-sha256", required=True)
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--negative-prompt", default="")
    parser.add_argument("--seed", type=int, default=27)
    guide = parser.add_mutually_exclusive_group()
    guide.add_argument("--push-in", action="store_true", help="supply a sequence of closer portrait crops as camera guides")
    guide.add_argument("--first-frame", action="store_true", help="anchor the first frame and leave the remaining frames to the model")
    guide.add_argument("--pose-guides", type=Path, help="pin five poses from the matched Beacon tilt control")
    parser.add_argument("--sequential-offload", action="store_true", help="offload model submodules between calls on a small GPU")
    parser.add_argument("--steps", type=int, default=20)
    parser.add_argument("--frames", type=int, choices=(17, 41, 121), default=FRAMES,
                        help="Number of frames for the separate 8 fps engineering probe")
    parser.add_argument("--ffmpeg", required=True, type=Path)
    run(parser.parse_args())
