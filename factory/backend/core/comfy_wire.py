"""HTTP boundary for the independently provisioned, loopback-only ComfyUI service."""

import json
import re
from time import monotonic

import httpx

STAGE = "creative.daily.comfy"
GPU_PHASES = ("SUBMITTING", "ACCEPTED", "QUEUED_REMOTE", "RUNNING_REMOTE", "OUTCOME_UNKNOWN")
VIDEO_LIMIT = 4 * 1024 * 1024


class Unavailable(Exception):
    pass


class Rejected(Exception):
    """ComfyUI confirmed that validation refused the prompt before admission."""


def matching_video_name(filename: object, prefix: str) -> bool:
    return isinstance(filename, str) and re.fullmatch(re.escape(prefix) + r"_[0-9]{5,}_.mp4", filename) is not None


def matching_shot(record: object, prompt_id: str, shot: dict) -> bool:
    """Match the prompt tuple shared by the queue and completed history records."""
    if not isinstance(record, list) or len(record) < 4 or record[1] != prompt_id or not isinstance(record[3], dict):
        return False
    actual = record[3].get("factory_shot")
    return isinstance(actual, dict) and type(actual.get("plan_version")) is int and actual == shot


class Comfy:
    def __init__(self, port: int):
        self.client = httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=5,
                                   trust_env=False, follow_redirects=False)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.client.close()

    def _read(self, method, route, *, limit=2 * 1024 * 1024, allow_missing=False, **kwargs):
        end = monotonic() + 10
        try:
            with self.client.stream(method, route, headers={"Accept-Encoding": "identity"}, **kwargs) as response:
                if allow_missing and response.status_code == 404:
                    return None
                prompt_error = method == "POST" and route == "/prompt" and response.status_code == 400
                if not prompt_error:
                    response.raise_for_status()
                if response.headers.get("content-encoding", "identity") != "identity":
                    raise Unavailable()
                data = bytearray()
                for chunk in response.iter_bytes(chunk_size=64 * 1024):
                    if len(data) + len(chunk) > limit or monotonic() > end:
                        raise Unavailable()
                    data.extend(chunk)
                if prompt_error:
                    try:
                        reason = json.loads(data)["error"]["type"]
                    except (ValueError, KeyError, TypeError, RecursionError):
                        raise Unavailable() from None
                    if reason in ("prompt_outputs_failed_validation", "prompt_no_outputs", "invalid_prompt"):
                        raise Rejected()
                    raise Unavailable()
                return bytes(data)
        except httpx.HTTPError:
            raise Unavailable() from None

    def json(self, method, route, **kwargs):
        try:
            result = json.loads(self._read(method, route, **kwargs))
        except (ValueError, RecursionError):
            raise Unavailable() from None
        if not isinstance(result, dict):
            raise Unavailable()
        return result

    def queue_records(self):
        data = self.json("GET", "/queue")
        for key in ("queue_running", "queue_pending"):
            rows = data.get(key)
            if not isinstance(rows, list) or not all(isinstance(row, list) and len(row) >= 2
                                                      and isinstance(row[1], str) for row in rows):
                raise Unavailable()
        return {key: data[key] for key in ("queue_running", "queue_pending")}

    def queue(self):
        return {key: {row[1] for row in rows} for key, rows in self.queue_records().items()}

    def history(self, prompt_id):
        return self.json("GET", f"/history/{prompt_id}").get(prompt_id)

    def video(self, filename, prefix):
        # Only the output from our fixed SaveVideo node can be downloaded.
        if not matching_video_name(filename, prefix):
            raise ValueError("COMFY_OUTPUT_IDENTITY_CHANGED")
        return self._read("GET", "/view", params={"filename": filename, "subfolder": "factory", "type": "output"},
                          limit=VIDEO_LIMIT, allow_missing=True)
