"""Account-filtered projections of trusted instances. Never accept a command or URL."""
from dataclasses import dataclass
from datetime import datetime, timezone

from factory.backend.ai.registry import ProviderRegistry, UnknownProvider
from factory.backend.core import ffmpeg
from factory.backend.core.ids import hash_payload
from factory.backend.services import daily_tools, social_daily as daily


def _port(**fields):
    return {"type": "object", "additionalProperties": False, "required": list(fields), "properties": fields}


_DIGEST = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
INPUT = _port(source_job_id={"type": "string", "pattern": "^[0-9A-HJKMNP-TV-Z]{26}$"}, source_sha256=_DIGEST)
OUTPUT = _port(sha256=_DIGEST, size_bytes={"type": "integer", "minimum": 1})
COST = {"currency": "USD", "unit": "run", "external_cost_micros": 0}
TOOL_ID = "daily.finalize"


@dataclass(frozen=True)
class LocalFinalizer:
    instance_id: str
    audio_kbps: int

    def finalize(self, source, encode):
        """Use the host's scoped renderer. The registry never supplies executable paths."""
        return encode(source, audio_kbps=self.audio_kbps)

    def describe(self, account, builds, error):
        capability = {
            "tool_id": TOOL_ID, "provider": "ffmpeg", "connection_id": self.instance_id,
            "auth_kind": "NONE", "input_schema": INPUT, "output_schema": OUTPUT,
            "cost": COST, "resource": "CPU", "execution": "QUEUE", "external_calls": False,
            "format": "video/mp4", "audio_kbps": self.audio_kbps, "cancel": True,
            "mux_timeout_s": 60, "revision": 1,
        }
        return {**capability, "display_name": f"FFmpeg · AAC {self.audio_kbps} kb/s",
                "readiness": "UNAVAILABLE" if error else "READY", "error_code": error,
                "capability_sha256": hash_payload([account, builds, capability])}


_LOCAL = ProviderRegistry([LocalFinalizer("ffmpeg-aac96", 96), LocalFinalizer("ffmpeg-aac128", 128)])


def inspect(settings, slug, account, *, fresh):
    allowed = settings.daily_edit_connections
    instances = [_LOCAL.get(key) for key in _LOCAL.ids()
                 if allowed is None or key in allowed.get(slug, ())]
    if not instances:
        return []
    builds = {}
    error = None
    try:
        edit = daily_tools.inspect_task(settings, "edit")
        if edit["state"] != "FILES_FOUND":
            error = "CUT_TOOL_" + edit["state"]
        else:
            tools = ffmpeg.locate(settings.ffmpeg_candidates())
            for name in ("ffmpeg", "ffprobe"):
                build = tools and ffmpeg.fingerprint(tools, name, fresh=fresh)
                if not build:
                    error = "CUT_TOOL_BUILD_UNAVAILABLE"
                    break
                builds[name] = build.sha256
    except OSError:
        error = "CUT_TOOL_UNREADABLE"
    offers = []
    for instance in instances:
        offer = instance.describe(account, builds, error)
        if offer.get("connection_id") != instance.instance_id or not callable(getattr(instance, "finalize", None)):
            continue
        offers.append(offer)
    return offers


def catalog(engine, settings, slug):
    with engine.connect() as conn:
        account = daily._account(conn, slug)
    tools = inspect(settings, slug, account, fresh=False)
    return {"schema": "factory.tools/1", "checked_at": datetime.now(timezone.utc).isoformat(), "tools": tools}


def resolve(settings, slug, account, selection):
    for tool in inspect(settings, slug, account, fresh=True):
        if tool["connection_id"] != selection["connection_id"]:
            continue
        if tool["readiness"] != "READY":
            daily.fail(tool["error_code"])
        if (tool.get("execution") != "QUEUE" or tool.get("resource") != "CPU"
                or tool.get("auth_kind") != "NONE" or tool.get("format") != "video/mp4"
                or tool.get("cancel") is not True or tool.get("mux_timeout_s") != 60
                or type(tool.get("audio_kbps")) is not int
                or tool.get("input_schema") != INPUT or tool.get("output_schema") != OUTPUT
                or tool.get("tool_id") != TOOL_ID or tool.get("audio_kbps") not in (96, 128)):
            daily.fail("CUT_TOOL_INCOMPATIBLE")
        if (tool.get("cost") != COST or tool.get("external_calls") is not False
                or type(tool["cost"].get("external_cost_micros")) is not int
                or tool["cost"]["external_cost_micros"] != 0):
            daily.fail("CUT_TOOL_BUDGET")
        if tool["capability_sha256"] != selection["capability_sha256"]:
            daily.fail("CUT_TOOL_CHANGED")
        return {key: tool[key] for key in ("connection_id", "tool_id", "capability_sha256", "audio_kbps")}
    daily.fail("CUT_TOOL_UNAVAILABLE", 422)


def execute(pin, render):
    """Call only a preflighted in-process adapter with a closed request and one scoped encode.

    The host keeps the receipt. An adapter cannot substitute output metadata for actual bytes.
    This is a contract for trusted code, not a sandbox for plugins.
    """
    try:
        adapter = _LOCAL.get(pin["connection_id"])
    except UnknownProvider:
        daily.fail("CUT_TOOL_UNAVAILABLE")
    source = {key: pin[key] for key in INPUT["required"]}
    receipt = None
    attempts = 0
    active = True

    def encode(request, *, audio_kbps):
        nonlocal receipt, attempts
        attempts += 1
        if (not active or attempts != 1 or type(request) is not dict or request != source
                or type(audio_kbps) is not int or audio_kbps != pin["audio_kbps"]):
            daily.fail("CUT_TOOL_INCOMPATIBLE")
        receipt = render(audio_kbps=audio_kbps)
        return {key: receipt[key] for key in OUTPUT["required"]}

    try:
        result = adapter.finalize(dict(source), encode)
    except TimeoutError:
        daily.fail("CUT_TOOL_TIMEOUT")
    finally:
        active = False
    if (attempts != 1 or receipt is None or type(result) is not dict
            or type(result.get("size_bytes")) is not int or type(result.get("sha256")) is not str
            or result != {key: receipt[key] for key in OUTPUT["required"]}):
        daily.fail("CUT_OUTPUT_CHANGED")
    return receipt
