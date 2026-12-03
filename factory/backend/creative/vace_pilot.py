"""Opt-in CLI for a single, local Wan VACE engineering shot with an explicit reference grant."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from sqlalchemy import select

from factory.backend.core import ffmpeg
from factory.backend.core.atomic import sha256_file
from factory.backend.core.ids import sha256_hex
from factory.backend.creative import reference_cut, vace_worker
from factory.backend.creative.models import CreativeReference
from factory.backend.database.base import make_engine, write_transaction
from factory.backend.review.service import ReviewError
from factory.backend.services import social_daily
from factory.backend.settings import get_settings


IDENTITY_ROLES = {"front", "three_quarter", "profile", "expression", "full_body"}


def generation_prompt(packet, shot):
    return "\n".join((packet["scenario"], shot["prompt"]))


def reference(conn, slug, packet, shot_number, digest):
    options = reference_cut.selection_options(conn, slug, packet)
    shot = next((r for r in options if r["number"] == shot_number), None)
    if not shot or not any(o["digest"] == digest and o["media"] == "image" and o["role"] in IDENTITY_ROLES
                           for o in shot["options"]):
        raise ValueError("VACE_PINNED_FICTIONAL_IMAGE_REQUIRED")
    account = social_daily._account(conn, slug)
    row = conn.execute(select(CreativeReference.data, CreativeReference.media_type).where(
        CreativeReference.account_id == account, CreativeReference.digest == digest)).one_or_none()
    if (not row or row.media_type not in ("image/png", "image/jpeg") or len(row.data) > 4*1024*1024
            or sha256_hex(row.data) != digest):
        raise ValueError("VACE_REFERENCE_CHANGED")
    return row.data


def _encode(settings, work, out, size):
    tools = ffmpeg.locate(settings.ffmpeg_candidates())
    if not tools:
        raise ValueError("VACE_FFMPEG_REQUIRED")
    encoder = ffmpeg.encoding_binary(tools.ffmpeg, "ffmpeg")
    probe = ffmpeg.encoding_binary(tools.ffprobe, "ffprobe") if tools.ffprobe else None
    if not encoder or not probe:
        raise ValueError("VACE_FFMPEG_REQUIRED")
    video = out / "pilot.mp4"
    result = ffmpeg.run(encoder, ["-v","error","-nostdin","-n","-protocol_whitelist","file","-f","image2",
        "-framerate",str(vace_worker.FPS),"-start_number","0","-i","frame-%02d.png","-map_metadata","-1",
        "-frames:v",str(vace_worker.FRAMES),"-an","-c:v","libx264","-threads","2","-pix_fmt","yuv420p",
        "-movflags","+faststart",str(video)], cwd=work, timeout=60)
    rows = reference_cut._probe(probe, video, "mov", out) if result.ok else []
    if len(rows) != 1 or (rows[0].get("codec_name"), rows[0].get("nb_frames"), rows[0].get("r_frame_rate"),
        rows[0].get("width"), rows[0].get("height")) != ("h264",str(vace_worker.FRAMES),"8/1",*size):
        raise ValueError("VACE_MEDIA_POSTCONDITION_FAILED")
    return video


def run_pilot(settings, engine, slug, packet, shot_number, digest, grant, seed, runtime, store, output,
              *, model_layout="native", push_in=False):
    if model_layout not in ("native", "gguf") or (push_in and model_layout != "gguf"):
        raise ValueError("VACE_UNKNOWN_LAYOUT_OR_GUIDE")
    if not isinstance(grant, str) or not 1 <= len(grant.strip()) <= 300:
        raise ValueError("VACE_CONDITIONING_EVIDENCE_REQUIRED")
    if not 0 <= seed < 2**32 or not isinstance(packet, dict) or packet.get("account_slug") != slug:
        raise ValueError("VACE_INVALID_INPUT")
    actual = social_daily.production_packet(engine, slug, packet["entry_id"])
    if actual != packet or len(packet["cast"]) != 1:
        raise ValueError("VACE_SINGLE_CAST_FROZEN_PACKET_REQUIRED")
    with engine.connect() as conn:
        data = reference(conn, slug, packet, shot_number, digest)
    shot = next(r for r in packet["shots"] if r["number"] == shot_number)
    size = {"9:16":[256,448], "16:9":[448,256], "1:1":[256,256]}[packet["ratio"]]
    request = {"prompt":generation_prompt(packet, shot), "reference":digest, "seed":seed, "size":size}
    if push_in:
        request["push_in"] = True
    runtime, store = vace_worker.local_path(runtime), vace_worker.local_path(store)
    if not runtime.is_file() or runtime.name.lower() not in ("python", "python.exe", "python3", "python3.11"):
        raise ValueError("VACE_LOCAL_PYTHON_REQUIRED")
    output = vace_worker.local_path(output)
    if output.exists() or not output.parent.is_dir():
        raise ValueError("VACE_NEW_OUTPUT_DIRECTORY_REQUIRED")
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".factory-vace-") as tmp:
        work = Path(tmp)
        (work / "reference").write_bytes(data)
        (work / "shot.json").write_text(json.dumps(request), encoding="utf8")
        # -I ignores user site/PYTHONPATH; no optional GPU packages enter Factory's own process.
        completed = subprocess.run([str(runtime), "-I", "-B", str(Path(vace_worker.__file__).resolve()),
            str(store), str(work), *([model_layout] if model_layout != "native" else [])],
            cwd=work, timeout=1800, capture_output=True, text=True, errors="replace")
        if completed.returncode:
            reason = next((line[:160] for line in reversed(completed.stderr.splitlines())
                           if line.startswith("VACE_")), "VACE_WORKER_FAILED")
            raise ValueError(reason)
        stage = work / "result"
        stage.mkdir()
        video = _encode(settings, work, stage, size)
        receipt = {"schema":"factory.vace-pilot.v1", "model":vace_worker.REPOSITORY,
                   "revision":vace_worker.REVISION, "packet_sha256":packet["packet_sha256"],
                   "account_slug":slug, "entry_id":packet["entry_id"], "shot":shot_number,
                   "reference_sha256":digest, "conditioning_permission_sha256":sha256_hex(grant.strip()),
                   "prompt_sha256":sha256_hex(request["prompt"]), "cast":packet["cast"][0]["sha256"],
                   "seed":seed, "frames":vace_worker.FRAMES, "fps":vace_worker.FPS, "dimensions":size,
                   "steps":20, "guidance_scale":5.0, "sha256":sha256_file(video), "approval":None,
                   "runtime":json.loads((work / "runtime.json").read_text(encoding="utf8"))}
        if model_layout == "gguf":
            manifest = vace_worker.GGUF_MANIFEST.read_bytes()
            if receipt["runtime"].get("manifest_sha256") != sha256_hex(manifest):
                raise ValueError("VACE_GGUF_MANIFEST_RECEIPT_MISMATCH")
            files = json.loads(manifest)["files"]
            receipt["model_layout"] = receipt["runtime"]["model_layout"]
            receipt["model_sources"] = [{"repo": repo, "revision": revision}
                                        for repo, revision in sorted({(f["repo"], f["revision"]) for f in files})]
        (stage / "receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf8")
        with write_transaction(engine) as conn:
            reference(conn, slug, packet, shot_number, digest)
            output.mkdir()
            stage.rename(output / "shot")
        return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("account", "packet", "reference", "conditioning-evidence", "runtime-python", "model-dir", "out"):
        parser.add_argument("--" + arg, required=True)
    parser.add_argument("--shot", required=True, type=int)
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--model-layout", choices=("native", "gguf"), default="native")
    parser.add_argument("--push-in", action="store_true", help="For GGUF, guide the camera with a sequence of closer portrait crops")
    args = parser.parse_args(argv)
    settings = get_settings()
    if not settings.db_path.is_file():
        print("VACE_DATABASE_REQUIRED", file=sys.stderr)
        return 1
    engine = make_engine(settings.db_url)
    try:
        with vace_worker.local_path(args.packet).open("rb") as stream:
            raw = stream.read(2*1024*1024+1)
        if len(raw) > 2*1024*1024:
            raise ValueError("VACE_PACKET_TOO_LARGE")
        result = run_pilot(settings, engine, args.account, json.loads(raw), args.shot, args.reference,
                           args.conditioning_evidence, args.seed, args.runtime_python, args.model_dir, args.out,
                           model_layout=args.model_layout, push_in=args.push_in)
        print(f"{Path(args.out).absolute() / 'shot' / 'pilot.mp4'}\nSHA-256 {result['sha256']}")
    except ReviewError as exc:
        print(exc.code, file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
        message = str(exc)
        print(message if message.startswith("VACE_") else f"VACE_PILOT_FAILED {type(exc).__name__}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())
