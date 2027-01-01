"""Muse JSON / MP4 boundary. The two simulators never use the Meta transport."""
import json
from collections import Counter
from collections.abc import Callable
from contextlib import closing, contextmanager
from email.utils import parsedate_to_datetime
from math import isclose
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from threading import Lock
from time import monotonic

import httpx
from pydantic import SecretStr

from factory.backend.ai.contract import FailureKind
from factory.backend.core import ffmpeg
from factory.backend.core.atomic import move_no_overwrite
from factory.backend.core.ids import new_ulid, sha256_hex, utcnow
from factory.backend.core.money import Money
from factory.backend.creative.replicate_result import ResultError

MOCK_MODEL_V1 = "muse-video-2.0"  # Pinned by the original studio.muse/1 documents.
MODEL = MOCK_MODEL_V1
PROVIDER = "meta-muse-mock"
META_PROVIDER = "meta-muse"
META_ESTIMATE = Money(1_200_000, "USD")  # 15 seconds of text-to-video at $0.08/s. Not a charge.
_OPERATION = r"video_[A-Za-z0-9_-]{1,100}"
MAX_BYTES = 16 * 1024 * 1024
POLL_SECONDS = 15


class OperationFailed(ResultError):
    """A terminal status for an acknowledged operation, independent of billing."""

    def __init__(self, provider: str, kind: FailureKind):
        super().__init__("MUSE_PROVIDER_FAILED")
        self.provider = provider
        self.kind = kind


class MediaMismatch(ResultError):
    """A completed probe measured incompatible media, independent of provider status."""

    def __init__(self):
        super().__init__("MUSE_MEDIA_MISMATCH")


class PollLater(ResultError):
    """Only for a GET on an acknowledged video. Never retry a create here."""

    def __init__(self, reason: str, delay_s: float = POLL_SECONDS, *, content: bool = False):
        super().__init__(reason)
        self.delay_s = delay_s
        self.content = content


def _retry_delay(value: str) -> float:
    # Avoid a tight loop even on a zero, stale or malformed Retry-After.
    value = value.strip()
    # Intermediaries can fold repeated numeric fields. Keep HTTP dates intact.
    if re.fullmatch(r"[0-9]+(?:\s*,\s*[0-9]+)+", value):
        return max(_retry_delay(item) for item in value.split(","))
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


def simulator(ctx, tools, expected, record, *, server=None, request_key=None):
    """Count requests at the simulated server, including an accepted but unacknowledged POST."""
    def handler(req):
        path = req.url.path
        if server:
            if (str(req.url.copy_with(path="/")) != server["origin"] + "/" or "authorization" in req.headers
                    or req.headers.get("idempotency-key") != (request_key if req.method == "POST" else None)):
                return httpx.Response(400)
        meta = dict(object="video", model=server["model"] if server else MODEL,
                    size="720x1280", seconds="15", prompt=expected["prompt"])
        if server:
            meta["request_key"] = request_key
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
                data = _sample(ctx, tools, operation)
                headers = {"Content-Type": "video/mp4"}
                if server:
                    headers.update({"X-Content-SHA256": sha256_hex(data), "X-Operation-ID": operation,
                                    "X-Request-Key": request_key})
                return httpx.Response(200, content=data, headers=headers)
            return httpx.Response(200, json=dict(meta, id=operation, status="completed", progress=100))
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def _unique_fields(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ResultError("MUSE_INVALID_RESPONSE")
    return row


def _reject_constant(_):
    raise ResultError("MUSE_INVALID_RESPONSE")


def _check_media(probe: Path, path: Path) -> None:
    # Bound decoding to the short beta signal. A faststart MP4 can report all
    # 360 frames and 15 seconds even when the tail of mdat is missing.
    result = ffmpeg.run(probe, [
        "-v", "error", "-protocol_whitelist", "file", "-f", "mov", "-threads", "2",
        "-max_pixels", "1048576", "-read_intervals", "%+#4096", "-count_frames", "-show_entries",
        "stream=codec_type,codec_name,width,height,sample_aspect_ratio,avg_frame_rate,nb_frames,nb_read_frames,sample_rate:"
        "stream_side_data=rotation:format=duration,nb_streams:frame=media_type,pts_time,nb_samples",
        "-of", "json", str(path),
    ], timeout=15)
    # ffprobe can log decode errors while still exiting with zero.
    if not result.ok or result.stderr.strip():
        raise ResultError("MUSE_MEDIA_MISMATCH")
    try:
        info = json.loads(result.stdout)
        streams, decoded = info["streams"], info["frames"]
        count = info["format"]["nb_streams"]
        duration = float(info["format"]["duration"])
        if (not isinstance(streams, list) or not streams or not isinstance(decoded, list) or not decoded
                or type(count) is not int or count != len(streams)):
            raise ResultError("MUSE_MEDIA_MISMATCH")
        tracks = {s["codec_type"]: s for s in streams}
        if "video" not in tracks or "audio" not in tracks:
            # Missing probe fields alone cannot establish that the delivery lacks a track.
            reported = Counter()
            for stream in streams:
                if not stream["codec_name"] or stream["codec_type"] not in ("audio", "video"):
                    raise ResultError("MUSE_MEDIA_MISMATCH")
                reported[stream["codec_type"]] += int(stream["nb_read_frames"])
            if reported != Counter(frame["media_type"] for frame in decoded):
                raise ResultError("MUSE_MEDIA_MISMATCH")
            raise MediaMismatch()
        v, a = tracks["video"], tracks["audio"]
        if (count != 2 or v["codec_name"] != "h264" or a["codec_name"] != "aac"
                or (v["width"], v["height"], v["avg_frame_rate"], v["nb_frames"]) != (720, 1280, "24/1", "360")
                # The requested 9:16 must also hold on display. Prepare treats unspecified SAR as square.
                or v.get("sample_aspect_ratio") not in (None, "0:1", "1:1")
                or any(tag.get("rotation", 0) for tag in v.get("side_data_list", []))
                or duration != 15):  # exact, as in whole_review
            raise MediaMismatch()
        # Check both clocks independently of stream order. Allow 1 ms timestamp
        # rounding and less than one video frame of AAC padding at the end.
        rate = int(a["sample_rate"])
        frames = samples = 0
        for frame in decoded:
            video = frame["media_type"] == "video"
            expected = frames / 24 if video else samples / rate
            if not isclose(float(frame["pts_time"]), expected, abs_tol=0.001):
                raise MediaMismatch()
            if video:
                frames += 1
            else:
                samples += frame["nb_samples"]
        if frames != 360 or not 15 <= samples / rate < 15 + 1 / 24:
            raise MediaMismatch()
    except (ValueError, KeyError, TypeError, ZeroDivisionError):
        raise ResultError("MUSE_MEDIA_MISMATCH") from None


class _Video:
    """Shared receipt validation. Each adapter owns its entire transport."""

    request_key: str | None = None
    model = MODEL

    def _read(self, path, body=None, *, video=False):
        cap = MAX_BYTES if video else 64 * 1024
        try:
            with self._open(path, body, video) as (r, deadline):
                if deadline is not None and monotonic() >= deadline:
                    raise ResultError("MUSE_READ_FAILED")
                if body is None and r.status_code in (429, 503):
                    delays = (_retry_delay(v) for v in r.headers.get_list("retry-after"))
                    raise PollLater(f"MUSE_GET_{r.status_code}", max(delays, default=POLL_SECONDS), content=video)
                mime = r.headers.get("content-type", "").partition(";")[0].strip().lower()
                if (r.status_code != 200 or mime != ("video/mp4" if video else "application/json")
                        or len(r.headers.get_list("content-type")) != 1
                        or r.headers.get("content-encoding", "identity").strip().lower() != "identity"):
                    raise ResultError("MUSE_INVALID_RESPONSE")
                length = r.headers.get("content-length")
                if length is not None:
                    if not re.fullmatch(r"[0-9]{1,10}", length):
                        raise ResultError("MUSE_INVALID_RESPONSE")
                    if int(length) > cap:
                        raise ResultError("MUSE_RESPONSE_TOO_LARGE")
                data = bytearray()
                for chunk in r.iter_bytes():
                    if deadline is not None and monotonic() >= deadline:
                        raise ResultError("MUSE_READ_FAILED")
                    if len(data) + len(chunk) > cap:
                        raise ResultError("MUSE_RESPONSE_TOO_LARGE")
                    data.extend(chunk)
                if length is not None and len(data) != int(length):
                    raise ResultError("MUSE_INVALID_RESPONSE")
                if video:
                    if self.request_key and (r.headers.get("x-content-sha256") != sha256_hex(data)
                            or r.headers.get("x-request-key") != self.request_key
                            or r.headers.get("x-operation-id") != path.split("/")[-2]):
                        raise ResultError("SERVER_CONTENT_MISMATCH")
                    return bytes(data)
                return json.loads(data.decode(), object_pairs_hook=_unique_fields, parse_constant=_reject_constant)
        except (ValueError, RecursionError):
            raise ResultError("MUSE_INVALID_RESPONSE") from None
        except httpx.HTTPError:
            raise ResultError("MUSE_READ_FAILED") from None

    def create(self, inputs: dict, token: str) -> str:
        row = self._read("/v1/videos", inputs)
        if (not isinstance(row, dict) or row.get("model") != self.model or row.get("object") != "video"
                or (self.request_key and row.get("request_key") != self.request_key)
                or row.get("error") is not None or row.get("prompt", inputs["prompt"]) != inputs["prompt"]
                or row.get("status") not in ("queued", "in_progress", "completed")
                or not isinstance(row.get("id"), str) or not re.fullmatch(_OPERATION, row["id"])):
            raise ResultError("MUSE_INVALID_ACK")
        return row["id"]

    def _failure_kind(self, row: dict) -> FailureKind | None:
        return None

    def _size_matches(self, row: dict) -> bool:
        return row.get("size") == "720x1280"

    def receive(self, prediction: str, inputs: dict, prompt_hash: str, path: Path, probe: Path) -> dict:
        if not isinstance(prediction, str) or not re.fullmatch(_OPERATION, prediction):
            raise ResultError("MUSE_OPERATION_CHANGED")
        url = f"/v1/videos/{prediction}"
        row = self._read(url)
        if (not isinstance(row, dict) or (row.get("id"), row.get("object"), row.get("model")) != (prediction, "video", self.model)
                or (self.request_key and row.get("request_key") != self.request_key)):
            raise ResultError("MUSE_OPERATION_CHANGED")
        if (row.get("prompt", inputs["prompt"]) != inputs["prompt"]
                or sha256_hex(inputs["prompt"].encode()) != prompt_hash):
            raise ResultError("MUSE_RESULT_MISMATCH")
        error = row.get("error")
        # A retry hint never authorizes another POST. Keep unknown shapes and
        # contradictory responses on the existing unconfirmed error path.
        if (row.get("status") == "failed"
                and self._size_matches(row) and row.get("seconds") == "15"
                and isinstance(error, dict) and type(error.get("retryable")) is bool):
            kind = self._failure_kind(row)
            if kind is not None:
                raise OperationFailed(self.provider, kind)
        if error is not None:
            raise ResultError("MUSE_RESULT_MISMATCH")
        if row.get("status") in ("queued", "in_progress"):
            raise PollLater("MUSE_PENDING")
        if (row.get("status") != "completed"
                or not self._size_matches(row) or row.get("seconds") != "15"):
            raise ResultError("MUSE_RESULT_MISMATCH")
        data = self._read(url+"/content", video=True)
        if len(data) < 16 or data[4:8] != b"ftyp":
            raise ResultError("MUSE_NOT_MP4")
        tmp = None
        try:
            with NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as f:
                tmp = Path(f.name)
                f.write(data)
            _check_media(probe, tmp)
            move_no_overwrite(tmp, path)
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
        return {"sha256": sha256_hex(data), "size_bytes": len(data)}


class OfflineVideo(_Video):
    """Only the in-memory simulator can service these requests."""

    origin = "https://muse.invalid"
    estimate = Money(0, "USD")

    def __init__(self, transport: httpx.MockTransport, *,
                 before_create: Callable[[httpx.Request], None] | None = None):
        if not isinstance(transport, httpx.MockTransport):
            raise TypeError("Only the offline transport is enabled")
        self.transport = transport
        self._before_create = before_create

    @contextmanager
    def _open(self, path, body, video):
        hooks = {"request": [self._before_create]} if body is not None and self._before_create else None
        with httpx.Client(transport=self.transport, base_url=self.origin, event_hooks=hooks,
                          headers={"Accept-Encoding": "identity"}, trust_env=False, follow_redirects=False) as client:
            headers = {"Idempotency-Key": self.request_key} if body is not None and self.request_key else {}
            with client.stream("GET" if body is None else "POST", path, json=body, headers=headers) as r:
                yield r, None


class MuseVideo(OfflineVideo):
    provider = PROVIDER
    inputs = staticmethod(inputs)

    def _failure_kind(self, row: dict) -> FailureKind | None:
        if self.provider == PROVIDER:
            return _muse_failure(row["error"])
        return None


def _muse_failure(error: dict) -> FailureKind | None:
    if error.get("code") == "content_policy_violation" and not error["retryable"]:
        return FailureKind.REJECTED
    if error.get("code") == "service_overloaded":
        return FailureKind.UNAVAILABLE
    return None


def _meta_inputs(body: dict) -> dict:
    if not isinstance(body, dict) or not isinstance(body.get("prompt"), str):
        raise ResultError("MUSE_INPUT_INVALID")
    recipe = inputs(body["prompt"], "9:16")
    if body != recipe or type(body["duration"]) is not int or re.search(r"[\ud800-\udfff]", recipe["prompt"]):
        raise ResultError("MUSE_INPUT_INVALID")
    return recipe


class MetaVideo(_Video):
    """A single authorized text recipe. The caller fences each attempt against its ledger.

    https://dev.meta.ai/docs/api-reference/videos/schemas
    """

    provider = META_PROVIDER
    estimate = META_ESTIMATE
    inputs = staticmethod(inputs)

    def __init__(self, token: str, *, before_request: Callable[[str, str | None], bool | None],
                 transport: httpx.MockTransport | None = None):
        if transport is not None and not isinstance(transport, httpx.MockTransport):
            raise TypeError("Only a mock transport may be injected")
        if not callable(before_request) or not isinstance(token, str) or not re.fullmatch(r"[!-~]{1,4096}", token):
            raise ResultError("META_CREDENTIAL_REQUIRED")
        self._token = SecretStr(token)
        self._before_request = before_request
        self._transport = transport
        # A one-shot latch. A lost response must consume it just like a successful POST.
        self._submit = Lock()

    @contextmanager
    def _open(self, path, body, video):
        if body is not None:
            if path != "/v1/videos" or video:
                raise ResultError("MUSE_INPUT_INVALID")
            body = _meta_inputs(body)
            kind, operation = "create", None
        else:
            match = re.fullmatch(rf"/v1/videos/({_OPERATION})(/content)?", path)
            if not match or bool(match[2]) != video or self._token.get_secret_value() in match[1]:
                raise ResultError("MUSE_OPERATION_CHANGED")
            kind, operation = ("content" if video else "status"), match[1]
        request = httpx.Request(
            "POST" if body is not None else "GET", "https://api.meta.ai" + path, json=body,
            headers={"Authorization": f"Bearer {self._token.get_secret_value()}", "Accept-Encoding": "identity",
                     "Accept": "video/mp4" if video else "application/json"},
            extensions={"timeout": httpx.Timeout(15, connect=5).as_dict()},
        )
        # Send exactly this request. No client redirects, cookies, URL logging, proxy or retry.
        transport = self._transport
        if transport is None:
            transport = httpx.HTTPTransport(trust_env=False, retries=0)
        with transport:
            if body is not None and not self._submit.acquire(blocking=False):
                raise ResultError("META_CREATE_BLOCKED")
            allowed = self._before_request(kind, operation)
            if allowed is not None and allowed is not True:
                raise ResultError("META_REQUEST_BLOCKED")
            deadline = monotonic() + (60 if video else 30)
            try:
                with closing(transport.handle_request(request)) as response:
                    yield response, deadline
            except (httpx.ReadError, httpx.ReadTimeout):
                # Only a fenced GET for an acknowledged ID can re-enter Studio's
                # existing polling window. A lost POST consumes the grant.
                if operation is None:
                    raise
                raise PollLater("MUSE_READ_FAILED", content=video) from None

    def _size_matches(self, row: dict) -> bool:
        # Meta VideoResource.size is optional. Reject a conflicting or null
        # value, and always measure the delivered MP4 in _check_media.
        return "size" not in row or super()._size_matches(row)

    def _read(self, path, body=None, *, video=False):
        try:
            result = super()._read(path, body, video=video)
        except (OSError, httpx.InvalidURL, httpx.StreamError):
            raise ResultError("MUSE_READ_FAILED") from None
        if not video and (not isinstance(result, dict) or result.get("type") != "video"
                          or type(result.get("created_at")) is not int or result.get("seconds") != "15"
                          or not self._size_matches(result)
                          or not isinstance(result.get("id"), str) or self._token.get_secret_value() in result["id"]):
            raise ResultError("MUSE_INVALID_ACK" if body is not None else "MUSE_RESULT_MISMATCH")
        return result

    def create(self, inputs: dict, token: str) -> str:
        if token != "":
            raise ResultError("META_CREDENTIAL_CHANGED")
        return super().create(inputs, "")

    def receive(self, prediction: str, inputs: dict, prompt_hash: str, path: Path, probe: Path) -> dict:
        recipe = _meta_inputs(inputs)
        if sha256_hex(recipe["prompt"].encode()) != prompt_hash:
            raise ResultError("MUSE_RESULT_MISMATCH")
        return super().receive(prediction, recipe, prompt_hash, path, probe)

    def _failure_kind(self, row: dict) -> FailureKind | None:
        if isinstance(row["error"].get("message"), str) and row.get("data") is None:
            return _muse_failure(row["error"])
        return None
