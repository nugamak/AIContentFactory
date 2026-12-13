"""On-demand checks for existing Daily tools. No inference, keys or queue writes."""

from __future__ import annotations

from typing import Literal

from factory.backend.avatar import piper_speech
from factory.backend.avatar.service import AvatarError
from factory.backend.core import comfy_wire, ffmpeg
from factory.backend.core.atomic import sha256_file
from factory.backend.creative import local_script
from factory.backend.review import captions
from factory.backend.services import daily_comfy
from factory.backend.settings import Settings

Task = Literal["voice", "script", "video", "edit"]


def _voice(settings: Settings, profile: str) -> str:
    try:
        piper_speech.verified_paths(settings, profile)
    except AvatarError as exc:
        return "CHANGED" if exc.code == "AVATAR_TTS_RUNTIME_CHANGED" else "MISSING"
    except OSError:
        return "UNREADABLE"
    return "VERIFIED"


def inspect_task(settings: Settings, task: Task) -> dict:
    if task == "voice":
        return {"voices": {name: _voice(settings, name) for name in piper_speech.VOICES}}
    if task == "edit":
        try:
            tools = ffmpeg.locate(settings.ffmpeg_candidates())
            if not tools or not tools.ffprobe:
                return {"state": "MISSING_TOOLS"}
            if sha256_file(captions.FONT_FILE) != captions.FONT_SHA256:
                return {"state": "FONT_CHANGED"}
        except OSError:
            return {"state": "UNREADABLE"}
        return {"state": "FILES_FOUND"}
    if task == "script":
        if not settings.gpu_enabled:
            return {"state": "GPU_DISABLED"}
        runtime = local_script.runtime_status()
        # Presence and size are not a successful load or a digest check.
        if runtime["available"]:
            return {"state": "FILES_FOUND"}
        return {"state": "MODEL_REQUIRED" if runtime["reason"] == "SCRIPT_MODEL_MISSING_OR_SIZE"
                else "RUNTIME_REQUIRED"}
    if task != "video":
        raise ValueError("Unsupported Daily task")
    result = {"free_mb_required": daily_comfy.GPU_MB + settings.gpu_vram_margin_mb}
    if not settings.gpu_enabled:
        return {**result, "state": "GPU_DISABLED"}
    if not settings.comfy_local_port:
        return {**result, "state": "PORT_REQUIRED"}
    if settings.desktop_cycle_sha:
        from factory import local_cycle

        try:
            root, _ = local_cycle.read_profile(settings.project_root, settings.desktop_cycle_sha)
            local_cycle.check_files(root)
        except (KeyError, OSError, ValueError):
            return {**result, "state": "CHANGED"}
        return {**result, "state": "LOCAL_ON_DEMAND"}
    try:
        # Same fixed loopback endpoint, deadlines and schema as the actual worker.
        # Neither the queue nor any of its identifiers are exposed to the UI.
        with comfy_wire.Comfy(settings.comfy_local_port) as service:
            service.queue()
    except comfy_wire.Unavailable:
        return {**result, "state": "UNREACHABLE"}
    return {**result, "state": "QUEUE_REACHABLE"}
