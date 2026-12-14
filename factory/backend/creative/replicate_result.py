"""Read one completed Replicate prediction into a local file for manual Daily import."""
import hashlib
import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

import httpx

from factory.backend.ai.providers import read_credential
from factory.backend.core.atomic import move_no_overwrite, sha256_file
from factory.backend.creative import reference_cut
from factory.backend.creative.vace_worker import local_path
from factory.backend.review.service import ReviewError


class ResultError(Exception):
    """Only locally defined messages may reach the console."""


MAX_TAKE = 4 * 1024 * 1024
_DELIVERY = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*replicate\.delivery")


def _read(transport, url, cap, deadline, *, token=None, create=None):
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise ResultError("RESULT_TIMEOUT")
    headers = {"Accept-Encoding": "identity"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    # A transport sends exactly this request. No client URL logging, redirects or shared cookies.
    request = httpx.Request("GET" if create is None else "POST", url, headers=headers, json=create,
                            extensions={"timeout": httpx.Timeout(min(15, remaining)).as_dict()})
    response = transport.handle_request(request)
    try:
        if response.status_code not in ((201, 202) if create is not None else (200,)):
            raise ResultError("PREDICTION_READ_FAILED" if token else "DELIVERY_READ_FAILED")
        if response.headers.get("content-encoding", "identity").lower() != "identity":
            raise ResultError("RESULT_ENCODING_UNSUPPORTED")
        length = response.headers.get("content-length")
        if length is not None and (not re.fullmatch(r"[0-9]{1,10}", length) or int(length) > cap):
            raise ResultError("RESULT_SIZE_INVALID")
        data = bytearray()
        for block in response.iter_bytes():
            if monotonic() >= deadline:
                raise ResultError("RESULT_TIMEOUT")
            if len(data) + len(block) > cap:
                raise ResultError("RESULT_SIZE_INVALID")
            data.extend(block)
        if not data or (length is not None and len(data) != int(length)):
            raise ResultError("RESULT_SIZE_INVALID")
        return data
    finally:
        response.close()


def _output(record, prediction, model):
    if not isinstance(record, dict) or record.get("id") != prediction or record.get("model") != model:
        raise ResultError("PREDICTION_MISMATCH")
    if record.get("status") in ("starting", "processing"):
        raise ResultError("PREDICTION_PENDING")
    if record.get("status") != "succeeded" or record.get("error") is not None or record.get("data_removed"):
        raise ResultError("PREDICTION_UNAVAILABLE")
    output = record.get("output")
    if isinstance(output, list) and len(output) == 1:
        output = output[0]
    if not isinstance(output, str) or not re.fullmatch(r"https://[!-~]{1,8192}", output) or "\\" in output:
        raise ResultError("SINGLE_DELIVERY_URL_REQUIRED")
    url = httpx.URL(output)
    if (url.scheme != "https" or not _DELIVERY.fullmatch(url.host) or url.port is not None
            or url.userinfo or "#" in output or "@" in output[8:].split("/", 1)[0]):
        raise ResultError("SINGLE_DELIVERY_URL_REQUIRED")
    return url


def check_destination(out: Path) -> Path:
    try:
        out = local_path(out)
    except ValueError:
        raise ResultError("NEW_MP4_PATH_REQUIRED") from None
    # FFprobe starts in a temporary child directory. Avoid a network read if a
    # conventional Windows working directory cannot represent it (UTF-16).
    if os.name == "nt" and (len(str(out.parent).encode("utf-16-le")) // 2 + 12 >= 248
                            or len(str(out).encode("utf-16-le")) // 2 >= 260):
        raise ResultError("RESULT_SHORTER_PATH_REQUIRED")
    if out.suffix.lower() != ".mp4" or not out.parent.is_dir() or out.exists() or out.is_symlink():
        raise ResultError("NEW_MP4_PATH_REQUIRED")
    return out


def fetch(prediction: str, model: str, out: Path, ffprobe: Path, *, expected_prompt_sha256: str | None = None,
          expected_input: dict | None = None) -> dict:
    """No create, polling, automatic retry, rights assignment or write to the Factory database."""
    if not re.fullmatch(r"[a-z0-9]{1,64}", prediction) or not re.fullmatch(r"[\w.-]{1,80}/[\w.-]{1,80}", model, re.ASCII):
        raise ResultError("INVALID_PREDICTION_OR_MODEL")
    out = check_destination(out)
    token = read_credential("replicate", "REPLICATE_API_TOKEN")
    if not token:
        raise ResultError("REPLICATE_CREDENTIAL_REQUIRED")
    deadline = monotonic() + 60
    try:
        with httpx.HTTPTransport(retries=0, trust_env=False) as transport:
            raw = _read(transport, f"https://api.replicate.com/v1/predictions/{prediction}",
                        512 * 1024, deadline, token=token)
            record = json.loads(raw)
            url = _output(record, prediction, model)
            if expected_prompt_sha256 is not None:
                inputs = record.get("input")
                prompt = inputs.get("prompt") if isinstance(inputs, dict) else None
                if not isinstance(prompt, str) or hashlib.sha256(prompt.encode()).hexdigest() != expected_prompt_sha256:
                    raise ResultError("PREDICTION_PROMPT_MISMATCH")
            if expected_input is not None and record.get("input") != expected_input:
                raise ResultError("PREDICTION_INPUT_MISMATCH")
            media = _read(transport, url, MAX_TAKE, deadline)
    except httpx.TimeoutException:
        raise ResultError("RESULT_TIMEOUT") from None
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, RecursionError, OSError):
        raise ResultError("RESULT_READ_FAILED") from None
    if media[4:8] != b"ftyp":
        raise ResultError("DAILY_H264_MP4_REQUIRED")
    with TemporaryDirectory(dir=out.parent) as temp:
        path = Path(temp) / "take.mp4"
        path.write_bytes(media)
        try:
            rows = reference_cut._probe(ffprobe, path, "mov", path.parent)
            video = [r for r in rows if r["codec_type"] == "video"]
            if (len(video) != 1 or video[0]["codec_name"] != "h264"
                    or not 0 < video[0]["width"] * video[0]["height"] <= 16_777_216):
                raise ResultError("DAILY_H264_MP4_REQUIRED")
            if expected_input is not None:
                stream = video[0]
                size = (480, 832) if expected_input["aspect_ratio"] == "9:16" else (832, 480)
                if ((stream["width"], stream["height"]) != size or int(stream["nb_frames"]) != 81
                        or not 5 <= float(stream["duration"]) <= 5.1):
                    raise ResultError("PREDICTION_PROFILE_MISMATCH")
        except (ReviewError, KeyError, TypeError, ValueError):
            raise ResultError("DAILY_H264_MP4_REQUIRED") from None
        digest = sha256_file(path)
        move_no_overwrite(path, out)
    binding = {}
    if expected_prompt_sha256 is not None:
        binding = {"prompt_sha256": expected_prompt_sha256,
                   "input_sha256": hashlib.sha256(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode()).hexdigest()}
    return {**binding, "provider": f"Replicate {prediction}", "model": model, "prediction_id": prediction,
            "sha256": digest, "size_bytes": len(media), "state": "LOCAL_FILE_ONLY"}
