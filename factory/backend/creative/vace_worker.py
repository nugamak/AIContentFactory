"""Isolated upstream Diffusers process for one reference-conditioned local pilot shot."""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from pathlib import Path


REVISION = "ec4d2cb062b548996b179d493fdd05340de702a1"
REPOSITORY = "Wan-AI/Wan2.1-VACE-1.3B-diffusers"
MANIFEST = Path(__file__).with_name("vace_1_3b_manifest.json")
FRAMES = 17
FPS = 8


def local_path(value):
    """Reject explicit shares before any filesystem lookup and mapped Windows network drives."""
    raw = os.fspath(value)
    if raw.replace("\\", "/").startswith("//") or "://" in raw:
        raise ValueError("VACE_LOCAL_PATH_REQUIRED")
    path = Path(raw).absolute()
    if os.name == "nt":
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) == 4:  # DRIVE_REMOTE
            raise ValueError("VACE_LOCAL_PATH_REQUIRED")
    return path


def verify_store(root):
    """Accept only regular files in the exact offline model payload. Never download."""
    root = local_path(root)
    if (not root.is_dir() or root.is_symlink()
            or bool(getattr(root.stat(follow_symlinks=False), "st_file_attributes", 0) & 1024)):
        raise ValueError("VACE_PINNED_STORE_MISSING")
    manifest = json.loads(MANIFEST.read_bytes())
    if (manifest["repo"], manifest["revision"]) != (REPOSITORY, REVISION):
        raise ValueError("VACE_MANIFEST_INVALID")
    expected = {r["path"]: r for r in manifest["files"]}
    actual = set()
    for path in root.rglob("*"):
        if path.is_symlink() or bool(getattr(path.stat(follow_symlinks=False), "st_file_attributes", 0) & 1024):
            raise ValueError("VACE_STORE_LINK")
        if path.is_file():
            actual.add(path.relative_to(root).as_posix())
    if actual != set(expected):
        raise ValueError("VACE_PINNED_FILES_INCOMPLETE_OR_UNEXPECTED")
    for name, row in expected.items():
        path = root / name
        if path.stat().st_size != row["size_bytes"]:
            raise ValueError("VACE_SIZE_MISMATCH " + name)
        if row["sha256_lfs"]:
            digest = hashlib.sha256()
            expected_sum = row["sha256_lfs"]
        else:
            digest = hashlib.sha1(f"blob {row['size_bytes']}\0".encode(), usedforsecurity=False)
            expected_sum = row["git_blob_sha1"]
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(2**20), b""):
                digest.update(chunk)
        if digest.hexdigest() != expected_sum:
            raise ValueError("VACE_HASH_MISMATCH " + name)


def network_offline():
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_DATASETS_OFFLINE="1",
                      HF_HUB_DISABLE_TELEMETRY="1", DO_NOT_TRACK="1")
    def audit(event, args):
        if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
            raise RuntimeError("VACE_NETWORK_DISABLED")
    sys.addaudithook(audit)


def generate(store, work):
    network_offline()
    verify_store(store)
    stage = "runtime"
    started = time.monotonic()
    # Emit only non-sensitive telemetry; never copy the prompt into failures.
    try:
        import diffusers
        import torch
        from diffusers import AutoencoderKLWan, WanVACEPipeline
        from PIL import Image

        if diffusers.__version__ != "0.36.0" or not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
            raise RuntimeError("VACE_QUALIFIED_CUDA_RUNTIME_REQUIRED")
        request = json.loads((work / "shot.json").read_bytes())
        image_source = work / "reference"
        if hashlib.sha256(image_source.read_bytes()).hexdigest() != request["reference"]:
            raise ValueError("VACE_REFERENCE_CHANGED")
        with Image.open(image_source) as img:
            if img.format not in {"PNG", "JPEG"} or img.width * img.height > 16_777_216:
                raise ValueError("VACE_IMAGE_UNSUPPORTED")
            image = img.convert("RGB")
        torch.cuda.reset_peak_memory_stats()
        free_before, total = torch.cuda.mem_get_info()
        stage = "model_load"
        vae = AutoencoderKLWan.from_pretrained(str(store), subfolder="vae", torch_dtype=torch.float32,
                                               local_files_only=True, use_safetensors=True)
        pipe = WanVACEPipeline.from_pretrained(str(store), vae=vae, torch_dtype=torch.bfloat16,
                                               local_files_only=True, use_safetensors=True)
        stage = "verify_text_length"
        if len(pipe.tokenizer(request["prompt"], truncation=False, add_special_tokens=True).input_ids) > 512:
            raise ValueError("VACE_PROMPT_EXCEEDS_CONTEXT")
        pipe.enable_sequential_cpu_offload()
        vae.enable_tiling()
        pipe.set_progress_bar_config(disable=True)
        stage = "inference"
        generator = torch.Generator(device="cpu").manual_seed(request["seed"])
        w, h = request["size"]
        with torch.inference_mode():
            frames = pipe(prompt=request["prompt"], reference_images=[image], width=w, height=h,
                          num_frames=FRAMES, num_inference_steps=20, guidance_scale=5.0,
                          generator=generator, output_type="pil").frames[0]
        if len(frames) != FRAMES or any(frame.size != (w, h) for frame in frames):
            raise RuntimeError("VACE_FRAME_COUNT_OR_SIZE")
        stage = "write_frames"
        for i, frame in enumerate(frames):
            frame.save(work / f"frame-{i:02}.png")
        report = {"diffusers":diffusers.__version__, "torch":torch.__version__, "device":torch.cuda.get_device_name(),
                  "gpu_total_bytes":total, "gpu_free_bytes_before_load":free_before,
                  "peak_allocated_bytes":torch.cuda.max_memory_allocated(),
                  "peak_reserved_bytes":torch.cuda.max_memory_reserved(), "elapsed_s":round(time.monotonic()-started,3)}
        (work / "runtime.json").write_text(json.dumps(report), encoding="utf8")
    except Exception as exc:
        print(f"VACE_FAILED stage={stage} error={type(exc).__name__}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(generate(Path(sys.argv[1]).absolute(), Path(sys.argv[2]).resolve()))
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
