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
    frames, metrics = vace_gguf.generate(args.store, image, args.prompt, args.negative_prompt,
                                         args.seed, (256, 256), args.steps, FRAMES, args.push_in)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as temp:
        out = Path(temp) / "shot"
        out.mkdir()
        result = out / "scene.mp4"
        pixels = b"".join(frame.convert("RGB").tobytes() for frame in frames)
        subprocess.run([args.ffmpeg, "-v", "error", "-nostdin", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "256x256",
                        "-r", str(FPS), "-i", "pipe:0", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-crf", "17", "-movflags", "+faststart", str(result)], input=pixels, check=True, timeout=90)
        report = {"seed": args.seed, "steps": args.steps, "frames": FRAMES, "fps": FPS, "dimensions": [256, 256],
                  "prompt": args.prompt, "negative_prompt": args.negative_prompt, "guidance_scale": 5.0,
                  "reference_sha256": args.image_sha256, "model_manifest_sha256": manifest_digest,
                  "raw_rgb_sha256": hashlib.sha256(pixels).hexdigest(), "mp4_sha256": hashlib.sha256(result.read_bytes()).hexdigest(),
                  **metrics}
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
    parser.add_argument("--push-in", action="store_true", help="supply a sequence of closer portrait crops as camera guides")
    parser.add_argument("--steps", type=int, default=20)
    parser.add_argument("--ffmpeg", required=True, type=Path)
    run(parser.parse_args())
