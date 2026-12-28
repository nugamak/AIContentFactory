"""Offline Meta Model API request projection for the existing Muse Studio rehearsal.

No client, transport, vault or dispatch. The caller supplies the pinned and current
context from independent sources. Only an explicitly synthetic bearer is representable.
See https://dev.meta.ai/docs/muse-video and https://dev.meta.ai/docs/pricing-rate-limits.
"""
from dataclasses import dataclass
import json
import re

import httpx

from factory.backend.core.ids import hash_payload
from factory.backend.core.money import Money
from factory.backend.creative import muse
from factory.backend.creative.replicate_result import ResultError


def _digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


@dataclass(frozen=True)
class Binding:
    account_id: str
    connection_id: str
    credential_revision: int
    project_id: str
    job_id: str
    version_sha256: str
    request_sha256: str
    safety_identifier: str | None = None  # optional, already pseudonymized by the caller

    def __post_init__(self):
        if (not all(isinstance(s, str) and s.strip() for s in (
                self.account_id, self.connection_id, self.project_id, self.job_id))
                or type(self.credential_revision) is not int or self.credential_revision < 1
                or not _digest(self.version_sha256) or not _digest(self.request_sha256)
                or (self.safety_identifier is not None and not _digest(self.safety_identifier))):
            raise ResultError("META_BINDING_INVALID")


def _payload(inputs: dict) -> dict:
    # Pin this specific Studio recipe. Never price or forward additional media.
    if not isinstance(inputs, dict) or not isinstance(inputs.get("prompt"), str):
        raise ResultError("META_INPUT_INVALID")
    expected = muse.inputs(inputs["prompt"], "9:16")
    if inputs != expected or type(inputs["duration"]) is not int:
        raise ResultError("META_INPUT_INVALID")
    return expected


def estimate(inputs: dict) -> Money:
    """Public standard price on 2026-12-28. Neither approval nor a ledger entry."""
    return Money(_payload(inputs)["duration"] * 80_000, "USD")


def failure_hint(row: dict, *, read: httpx.Request, saved: Binding, current: Binding) -> str | None:
    """Only for a decoded 200 status response to a previously authorized GET.

    No hint on missing, inconsistent or unfamiliar evidence. A failed operation
    proves neither the amount charged nor permission to send another POST.
    """
    if not isinstance(row, dict) or not isinstance(saved, Binding) or current != saved:
        return None
    op = row.get("id")
    if (not isinstance(op, str) or not re.fullmatch(r"video_[A-Za-z0-9_-]{1,100}", op)
            or read.method != "GET" or str(read.url) != f"https://api.meta.ai/v1/videos/{op}"
            or row.get("object") != "video" or row.get("model") != muse.MODEL
            or row.get("status") != "failed" or row.get("size") != "720x1280" or row.get("seconds") != "15"):
        return None
    if "prompt" in row:
        prompt = row["prompt"]
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 240:
            return None
        if hash_payload(muse.inputs(prompt, "9:16")) != saved.request_sha256:
            return None
    error = row.get("error")
    if not isinstance(error, dict) or type(error.get("retryable")) is not bool:
        return None
    if error.get("code") == "content_policy_violation" and not error["retryable"]:
        return "META_VIDEO_POLICY"
    if error.get("code") == "service_overloaded":
        return "META_VIDEO_OVERLOADED"
    return None


def prepare(request: httpx.Request, *, saved: Binding, current: Binding,
            operation_id: str | None, first_submit: bool = False) -> httpx.Request:
    """Map one existing offline request to a non-dispatched HTTP specimen.

    first_submit comes only from the initial ledger claim. A missing operation
    alone never authorizes POST. All reads require the exact accepted ID.
    """
    if not isinstance(saved, Binding) or saved != current:
        raise ResultError("META_BINDING_CHANGED")
    url = request.url
    if (url.scheme != "https" or url.host != "muse.invalid" or url.port is not None
            or url.userinfo or url.query or url.fragment or "authorization" in request.headers):
        raise ResultError("META_UNEXPECTED_ORIGIN")
    path = "/v1/videos"
    body = None
    if request.method == "POST":
        if first_submit is not True or operation_id is not None or url.raw_path != path.encode():
            raise ResultError("META_CREATE_BLOCKED")
        # Inspect the JSON that the existing MuseVideo actually serialized.
        try:
            body = _payload(json.loads(request.content.decode(), object_pairs_hook=muse._unique_fields))
        except (ValueError, RecursionError):
            raise ResultError("META_INPUT_INVALID") from None
        if request.headers.get("content-type") != "application/json" or hash_payload(body) != saved.request_sha256:
            raise ResultError("META_REQUEST_CHANGED")
        if saved.safety_identifier:
            body["safety_identifier"] = saved.safety_identifier
    else:
        if (request.method != "GET" or first_submit or request.content or not isinstance(operation_id, str)
                or not re.fullmatch(r"video_[A-Za-z0-9_-]{1,100}", operation_id)):
            raise ResultError("META_READ_BLOCKED")
        path += "/" + operation_id
        if url.raw_path == (path + "/content").encode():
            path += "/content"
        elif url.raw_path != path.encode():
            raise ResultError("META_OPERATION_CHANGED")

    return httpx.Request(request.method, "https://api.meta.ai" + path, json=body, headers={
        "Authorization": "Bearer offline-specimen-only", "Accept-Encoding": "identity",
        "Accept": "video/mp4" if path.endswith("/content") else "application/json",
    })
