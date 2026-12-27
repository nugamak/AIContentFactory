"""Muse Video 2 JSON / MP4 boundary. This beta provides only a local HTTP transport."""
import json
from email.utils import parsedate_to_datetime
from pathlib import Path
import re

import httpx

from factory.backend.core import ffmpeg
from factory.backend.core.ids import new_ulid, sha256_hex, utcnow
from factory.backend.core.money import Money
from factory.backend.creative.replicate_result import ResultError

MODEL = "muse-video-2.0"
PROVIDER = "meta-muse-mock"
MAX_BYTES = 16 * 1024 * 1024
POLL_SECONDS = 15


class PollLater(ResultError):
    """Only for a GET on an acknowledged video. Never retry a create here."""

    def __init__(self, reason: str, delay_s: float = POLL_SECONDS, *, content: bool = False):
        super().__init__(reason)
        self.delay_s = delay_s
        self.content = content


def _retry_delay(value: str) -> float:
    # Avoid a tight loop even on a zero, stale or malformed Retry-After.
    value = value.strip()
    if value.isascii() and value.isdecimal():
        digits = value.lstrip("0") or "0"
        return max(POLL_SECONDS, int(digits)) if len(digits) <= 9 else float("inf")
    try:
        when = parsedate_to_datetime(value)
        if when.tzinfo is not None:
            return max(POLL_SECONDS, (when - utcnow()).total_seconds())
    except (ValueError, TypeError, OverflowError):
        pass
    return POLL_SECONDS


def inputs(prompt: str, ratio: str) -> dict:
    if ratio != "9:16" or not 1 <= len(prompt) <= 240 or not prompt.strip():
        raise ResultError("MUSE_INPUT_INVALID")
    return dict(model=MODEL, prompt=prompt, duration=15, ratio=ratio, resolution="720p")


def _sample(ctx, tools, operation):
    # A local moving test signal, not generated imagery. Never interpolate user input.
    path = ctx.attempt_dir / "signal.mp4"
    color = sha256_hex(operation.encode())[:6]
    args = ["-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
            f"gradients=size=720x1280:rate=24:c0=0x172842:c1=0x{color}:c2=0x39b6c0:nb_colors=3:seed=71:speed=0.1",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
            "-t", "15", "-vf", "format=yuv420p", "-af", "volume=0.45",
            "-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-crf", "20",
            "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", "-n", str(path)]
    if not ffmpeg.run(tools.ffmpeg, args, timeout=100, cancel=ctx.cancel).ok or path.stat().st_size > MAX_BYTES:
        raise ResultError("MUSE_FIXTURE_FAILED")
    return path.read_bytes()


def simulator(ctx, tools, expected, record):
    """Count requests at the simulated server, including an accepted but unacknowledged POST."""
    def handler(req):
        path = req.url.path
        meta = dict(object="video", model=MODEL, size="720x1280", seconds="15", prompt=expected["prompt"])
        if req.method == "POST" and path == "/v1/videos":
            if json.loads(req.content) != expected:
                return httpx.Response(400)
            operation = "video_" + new_ulid()
            record("create", operation)
            if ctx.payload["scenario"] == "lost":
                raise httpx.ReadTimeout("response lost", request=req)
            return httpx.Response(200, json=dict(meta, id=operation, status="queued"))
        match = re.fullmatch(r"/v1/videos/(video_[A-Za-z0-9_-]+)(/content)?", path)
        if req.method == "GET" and match:
            operation = match[1]
            if not record("content" if match[2] else "status", operation):
                return httpx.Response(404)
            if match[2]:
                return httpx.Response(200, content=_sample(ctx, tools, operation), headers={"Content-Type": "video/mp4"})
            return httpx.Response(200, json=dict(meta, id=operation, status="completed", progress=100))
        return httpx.Response(404)

    return httpx.MockTransport(handler)


class MuseVideo:
    provider = PROVIDER
    model = MODEL
    estimate = Money(0, "USD")  # simulator only
    inputs = staticmethod(inputs)

    def __init__(self, transport: httpx.MockTransport):
        if not isinstance(transport, httpx.MockTransport):
            raise TypeError("Only the offline transport is enabled")
        self.transport = transport

    def _read(self, path, body=None, *, video=False):
        cap = MAX_BYTES if video else 64 * 1024
        try:
            with httpx.Client(transport=self.transport, base_url="https://muse.invalid",
                              trust_env=False, follow_redirects=False) as client:
                with client.stream("GET" if body is None else "POST", path, json=body) as r:
                    if body is None and r.status_code in (429, 503):
                        raise PollLater(f"MUSE_GET_{r.status_code}", _retry_delay(r.headers.get("Retry-After", "")),
                                        content=video)
                    mime = r.headers.get("content-type", "").split(";")[0]
                    if r.status_code != 200 or mime != ("video/mp4" if video else "application/json"):
                        raise ResultError("MUSE_INVALID_RESPONSE")
                    data = bytearray()
                    for chunk in r.iter_bytes():
                        if len(data) + len(chunk) > cap:
                            raise ResultError("MUSE_RESPONSE_TOO_LARGE")
                        data.extend(chunk)
                    return bytes(data) if video else json.loads(data)
        except (ValueError, RecursionError, httpx.HTTPError):
            raise ResultError("MUSE_READ_FAILED") from None

    def create(self, inputs: dict, token: str) -> str:
        row = self._read("/v1/videos", inputs)
        if (not isinstance(row, dict) or row.get("model") != MODEL or row.get("object") != "video"
                or row.get("status") not in ("queued", "in_progress", "completed")
                or not isinstance(row.get("id"), str) or not re.fullmatch(r"video_[A-Za-z0-9_-]{1,100}", row["id"])):
            raise ResultError("MUSE_INVALID_ACK")
        return row["id"]

    def receive(self, prediction: str, inputs: dict, prompt_hash: str, path: Path, probe: Path) -> dict:
        if not re.fullmatch(r"video_[A-Za-z0-9_-]{1,100}", prediction):
            raise ResultError("MUSE_OPERATION_CHANGED")
        url = f"/v1/videos/{prediction}"
        row = self._read(url)
        if not isinstance(row, dict) or (row.get("id"), row.get("object"), row.get("model")) != (prediction, "video", MODEL):
            raise ResultError("MUSE_OPERATION_CHANGED")
        if row.get("status") in ("queued", "in_progress"):
            raise PollLater("MUSE_PENDING")
        if (row.get("status") != "completed" or row.get("prompt", inputs["prompt"]) != inputs["prompt"]
                or sha256_hex(inputs["prompt"].encode()) != prompt_hash
                or row.get("size") != "720x1280" or row.get("seconds") != "15"):
            raise ResultError("MUSE_RESULT_MISMATCH")
        data = self._read(url+"/content", video=True)
        if len(data) < 16 or data[4:8] != b"ftyp":
            raise ResultError("MUSE_NOT_MP4")
        with path.open("xb") as f:
            f.write(data)
        result = ffmpeg.run(probe, ["-v", "error", "-show_streams", "-of", "json", str(path)], timeout=15)
        streams = json.loads(result.stdout)["streams"] if result.ok else []
        if (len(streams) != 2 or streams[0].get("codec_name") != "h264" or streams[1].get("codec_name") != "aac"
                or (streams[0].get("width"), streams[0].get("height")) != (720, 1280)
                or streams[0].get("avg_frame_rate") != "24/1" or streams[0].get("nb_frames") != "360"):
            raise ResultError("MUSE_MEDIA_MISMATCH")
        return {"sha256": sha256_hex(data), "size_bytes": len(data)}
