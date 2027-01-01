"""Proposed owner-hosted video contract. Only the local, zero-cost test signal is enabled."""
import re
from ipaddress import IPv4Address

import httpx

from factory.backend.ai.contract import FailureKind
from factory.backend.creative import muse
from factory.backend.creative.replicate_result import ResultError

PROVIDER = "server-video-mock"
KIND = "video_server"
SCHEMA = "studio.video-server/1"
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_MODEL = r"[A-Za-z0-9][A-Za-z0-9._-]*"


def profile(origin: str, model: str) -> dict:
    # A host is inert configuration. No path, token, fragment, userinfo, escapes
    # or alternative URL interpretations. Never resolve a user-supplied host.
    match = re.fullmatch(r"https://([a-z0-9.-]+)(?::([1-9][0-9]{0,4}))?/?", origin, re.ASCII | re.I)
    if not match or len(match[1]) > 253:
        raise ValueError("invalid server origin")
    host, port = match[1].lower(), int(match[2] or 443)
    if port > 65535 or not re.fullmatch(rf"{_LABEL}(?:\.{_LABEL})+", host):
        raise ValueError("invalid host or port")
    if re.fullmatch("0x[0-9a-f]*", host.split(".")[-1]):
        raise ValueError("ambiguous numeric host")
    if host.split(".")[-1].isdigit():
        host = str(IPv4Address(host))
    if len(model) > 128 or not re.fullmatch(rf"{_MODEL}(?:/{_MODEL})*", model):
        raise ValueError("invalid video model")
    return {"schema": SCHEMA, "mode": "MOCK", "origin": f"https://{host}" + (f":{port}" if port != 443 else ""),
            "model": model}


def inputs(server, prompt, ratio):
    return {**muse.inputs(prompt, ratio), "model": server["model"]}


class ServerVideo(muse.OfflineVideo):
    provider = PROVIDER

    def __init__(self, server, transport, request_key, *, before_create=None):
        super().__init__(transport, before_create=before_create)
        if not re.fullmatch("[0-9a-f]{64}", request_key):
            raise ResultError("SERVER_REQUEST_INVALID")
        self.request_key = request_key
        self.origin = server["origin"]
        self.model = server["model"]

    def inputs(self, prompt, ratio):
        return inputs({"model": self.model}, prompt, ratio)

    def _check_inputs(self, inputs):
        if (not isinstance(inputs, dict) or not isinstance(inputs.get("prompt"), str)
                or inputs != self.inputs(inputs["prompt"], "9:16")):
            raise ResultError("SERVER_REQUEST_INVALID")

    def create(self, inputs, token):
        if token:
            raise ResultError("SERVER_REQUEST_INVALID")
        self._check_inputs(inputs)
        return super().create(inputs, "")

    def receive(self, prediction, inputs, prompt_hash, path, probe):
        # A reply matching this client alone cannot validate a resumed plan.
        self._check_inputs(inputs)
        return super().receive(prediction, inputs, prompt_hash, path, probe)

    def _failure_kind(self, row: dict) -> FailureKind | None:
        # §P only, after validating the accepted ID, model, key and media contract.
        error = row["error"]
        progress = row.get("progress", 0)
        if (self.provider == PROVIDER and self.request_key
                and row.keys() <= {"id", "object", "model", "request_key", "status", "size",
                                  "seconds", "prompt", "progress", "error"}
                and type(progress) is int and progress == 0
                and error.keys() <= {"code", "retryable", "message"}
                and isinstance(error.get("message", ""), str)
                and error.get("code") == "content_policy_violation" and error["retryable"] is False):
            return FailureKind.REJECTED
        return None


def probe(server):
    """Test capability negotiation against a fixture, never against the saved address."""
    def models(request):
        if (request.method != "GET" or str(request.url) != server["origin"] + "/v1/models"
                or "authorization" in request.headers):
            return httpx.Response(400)
        return httpx.Response(200, json={"data": [{"id": server["model"], "task": "text-to-video"}]})

    client = muse.OfflineVideo(httpx.MockTransport(models))
    client.origin = server["origin"]
    result = client._read("/v1/models")
    if result != {"data": [{"id": server["model"], "task": "text-to-video"}]}:
        raise ResultError("SERVER_MODEL_UNAVAILABLE")
