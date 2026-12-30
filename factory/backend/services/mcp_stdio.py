"""A bounded MCP tools session for a verified interactive host (§147C). No entry point."""
import json
from hmac import compare_digest
from threading import Lock
from typing import BinaryIO, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, PrivateAttr

from factory.backend.core.ids import canonical_json, hash_payload, sha256_hex, utcnow
from factory.backend.creative.contracts import Digest
from factory.backend.services.tool_gateway import INSPECT, MAX_RESULT_BYTES, ToolError, ToolGateway, _Episode

PROTOCOL = "2025-11-25"
MAX_LINE = 8192
MAX_FRAMES = 32


class _GrantUse:
    """Keep admission local to the host's approval, shared by copies of the grant."""

    def __init__(self):
        self._lock = Lock()
        self._claimed = False
        self._revoked = False

    def __deepcopy__(self, memo):
        return self

    def claim(self):
        with self._lock:
            if self._claimed or self._revoked:
                return False
            self._claimed = True
            return True

    def revoke(self):
        with self._lock:
            self._revoked = True

    def active(self):
        with self._lock:
            return self._claimed and not self._revoked


class EpisodeGrant(BaseModel):
    """Trusted host policy. The manifest binds account, slug, tool, effects and schemas."""
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", hide_input_in_errors=True,
                              revalidate_instances="always")

    client_id: str = Field(pattern=r"^mcp-client:[A-Za-z0-9][A-Za-z0-9._-]*$", max_length=40)
    token_sha256: Digest = Field(repr=False, exclude=True)
    manifest_sha256: Digest
    pin_sha256: Digest
    expires_at: AwareDatetime
    permission: Literal["OFF", "READ"] = "OFF"
    _use: _GrantUse = PrivateAttr(default_factory=_GrantUse)

    def revoke(self) -> None:
        """Stop further work at the next boundary. The host still owns blocked I/O."""
        self._use.revoke()

    def _active(self) -> bool:
        return self._use.active() and utcnow() < self.expires_at


def _admit(gateway, grant, verified_client_id, token):
    if (type(grant) is not EpisodeGrant or type(gateway) is not ToolGateway
            or type(verified_client_id) is not str or type(token) is not bytes or len(token) != 32):
        return None
    grant = EpisodeGrant.model_validate(grant)
    if (grant.client_id != verified_client_id or grant.permission != "READ" or gateway.permission != "READ"
            or grant.expires_at <= utcnow() or not compare_digest(grant.token_sha256, sha256_hex(token))):
        return None
    manifest = gateway.manifest(INSPECT)
    contract = {k: v for k, v in manifest.items() if k != "sha256"}
    if (manifest["sha256"] != grant.manifest_sha256 or gateway.approved_sha256 != grant.manifest_sha256
            or hash_payload([gateway.account_id, gateway.slug, contract]) != grant.manifest_sha256
            or manifest["kind"] != "READ" or manifest["side_effects"] or manifest["external_cost_micros"]
            or manifest["max_result_bytes"] != MAX_RESULT_BYTES or manifest["tool"]["name"] != INSPECT):
        return None
    tool = manifest["tool"]
    return {"name": INSPECT, "description": tool["description"], "inputSchema": tool["parameters"],
            "outputSchema": manifest["output_schema"],
            "annotations": {"readOnlyHint": True, "openWorldHint": False}}


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def _error(code, request_id=None):
    text = {-32700: "Parse error", -32600: "Invalid request", -32601: "Method not found",
            -32602: "Invalid params", -32002: "Not initialized"}[code]
    response = {"jsonrpc": "2.0", "error": {"code": code, "message": text}}
    if request_id is not None:
        response["id"] = request_id
    return response


def _failed(message):
    return {"isError": True, "content": [{"type": "text", "text": message}]}


class _Session:
    def __init__(self, gateway, descriptor, grant):
        self.gateway = gateway
        self.descriptor = descriptor
        self.grant = grant
        self.seen = set()
        self.state = "start"
        self.used = False

    def _read(self, arguments):
        # Even a failed or out-of-scope attempt consumes this session's read.
        if self.used:
            return _failed("Session read limit reached")
        self.used = True
        if hash_payload(arguments) != self.grant.pin_sha256 or not self.grant._active():
            return _failed("Episode unavailable")
        try:
            result = self.gateway.call(INSPECT, arguments)
            text = canonical_json(result)
            if (len(text.encode("utf-8")) > MAX_RESULT_BYTES or result["pin"] != arguments
                    or type(result["external_cost_micros"]) is not int):
                return _failed("Episode unavailable")
            # Validate the exact serialized value for both text and structured output.
            _Episode.model_validate_json(text)
        except (ToolError, ValueError, KeyError, TypeError):
            return _failed("Episode unavailable")
        return {"content": [{"type": "text", "text": text}], "structuredContent": result, "isError": False}

    def handle(self, raw):
        try:
            msg = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
            # Reject non-finite numbers and lone surrogates, including in ignored metadata.
            json.dumps(msg, allow_nan=False, ensure_ascii=False).encode("utf-8")
        except (ValueError, RecursionError):
            return _error(-32700)
        if type(msg) is not dict:
            return _error(-32600)
        key = msg.get("id")
        if "id" in msg:
            if not (type(key) is int and abs(key) < 2**53 or type(key) is str and 0 < len(key) <= 128):
                return _error(-32600)
            if key in self.seen:
                return _error(-32600, key)
            self.seen.add(key)
        if (msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str)
                or msg.keys() - {"method", "id", "params", "jsonrpc"}):
            return _error(-32600, key)
        method = msg["method"]
        params = msg.get("params", {})
        if type(params) is not dict or type(params.pop("_meta", {})) is not dict:
            params = None
        if "id" not in msg:
            if method == "notifications/initialized" and params == {} and self.state == "negotiated":
                self.state = "ready"
            return None
        if params is None:
            return _error(-32602, key)
        if method == "ping" and not params:
            result = {}
        elif method == "initialize":
            if self.state != "start":
                return _error(-32600, key)
            client = params.get("clientInfo")
            version = params.get("protocolVersion")
            if (params.keys() != {"clientInfo", "capabilities", "protocolVersion"}
                    or not isinstance(client, dict) or not isinstance(params.get("capabilities"), dict)
                    or not isinstance(version, str) or not version
                    or any(not isinstance(client.get(k), str) or not client[k] for k in ("name", "version"))):
                return _error(-32602, key)
            # Client metadata can negotiate protocol support but cannot grant authority.
            self.state = "negotiated"
            result = {"protocolVersion": PROTOCOL, "serverInfo": {"name": "KadrDeck", "version": "1"},
                      "capabilities": {"tools": {"listChanged": False}}}
        elif self.state != "ready":
            return _error(-32002, key)
        elif method == "tools/list" and not params:
            result = {"tools": [self.descriptor]}
        elif method == "tools/call" and params.get("name") == INSPECT and params.keys() <= {"name", "arguments"}:
            arguments = params.get("arguments", {})
            if type(arguments) is not dict:
                return _error(-32602, key)
            result = self._read(arguments)
        else:
            return _error(-32602 if method in ("tools/list", "tools/call", "ping") else -32601, key)
        return {"jsonrpc": "2.0", "id": key, "result": result}


def serve_stdio(source: BinaryIO, sink: BinaryIO, gateway: ToolGateway, *, grant: EpisodeGrant | None = None,
                verified_client_id: str | None = None, token: bytes | None = None) -> bool:
    """Process one host-owned pair of binary streams. True means clean EOF after initialization."""
    try:
        descriptor = _admit(gateway, grant, verified_client_id, token)
        # Claim the original object. Revalidation in _admit builds a fresh policy view.
        if descriptor is None or not grant._use.claim():
            return False
        session = _Session(gateway, descriptor, grant)
        for _ in range(MAX_FRAMES):
            if not grant._active():
                return False
            raw = source.readline(MAX_LINE + 1)
            if not grant._active():
                return False
            if not raw:
                return session.state == "ready"
            if len(raw) > MAX_LINE or not raw.endswith(b"\n"):
                return False
            reply = session.handle(raw)
            if reply is not None:
                out = canonical_json(reply).encode("utf-8") + b"\n"
                if len(out) > MAX_LINE or not grant._active() or sink.write(out) != len(out):
                    return False
                sink.flush()
    except Exception:
        # Never pass parser, database, grant or stream diagnostics to the peer or a logger.
        return False
    return False
