"""Read-only reconciliation of a Factory shot on an operator's local ComfyUI."""
import json
import re
from pathlib import Path
from urllib.parse import urlencode
from uuid import UUID

from factory.backend.core.comfy_wire import Comfy, Unavailable, matching_video_name

MAX_RECORD_BYTES = 2 * 1024 * 1024
SHOT_FIELDS = {"plan_id", "plan_version", "plan_sha256", "scene_id"}


def canonical_uuid(value: object) -> bool:
    try:
        return isinstance(value, str) and str(UUID(value)) == value
    except ValueError:
        return False


def read_request(path: Path) -> tuple[str, dict, str]:
    with path.open("rb") as stream:
        raw = stream.read(MAX_RECORD_BYTES + 1)
    if len(raw) > MAX_RECORD_BYTES:
        raise ValueError("the exported request is too large")
    try:
        data = json.loads(raw)
        attempt = data["prompt_id"]
        shot = data["extra_data"]["factory_shot"]
        prefix = data["prompt"]["11"]["inputs"]["filename_prefix"]
    except (KeyError, TypeError, RecursionError) as exc:
        raise ValueError("expected an exported Factory ComfyUI request") from exc
    if (not canonical_uuid(attempt) or not isinstance(shot, dict) or set(shot) != SHOT_FIELDS
            or not canonical_uuid(shot["plan_id"]) or type(shot["plan_version"]) is not int
            or shot["plan_version"] < 1 or not isinstance(shot["plan_sha256"], str)
            or not re.fullmatch(r"[a-f0-9]{64}", shot["plan_sha256"]) or not isinstance(shot["scene_id"], str)
            or not isinstance(prefix, str)):
        raise ValueError("invalid Factory attempt or saved shot identity")
    document = shot["plan_id"]
    version = shot["plan_version"]
    legacy = rf"legacy:{document}:{version}:[1-9]\d*"
    if (not canonical_uuid(shot["scene_id"]) and not re.fullmatch(legacy, shot["scene_id"])) or not re.fullmatch(
            rf"factory/{shot['plan_sha256'][:12]}-shot-[1-9]\d*-{attempt}", prefix):
        raise ValueError("the output prefix does not describe this Factory attempt")
    return attempt, shot, prefix


def _finished(entry: object, attempt: str, shot: dict, prefix: str) -> dict:
    try:
        record = entry["prompt"]
        status = entry["status"]
        if record[1] != attempt or record[3].get("factory_shot") != shot:
            return {"state": "IDENTITY_MISMATCH"}
        if status["status_str"] != "success" or status.get("completed") is not True:
            return {"state": "FAILED"}
        outputs = entry["outputs"]["11"]
        expected = prefix.split("/")[-1]
        locators = {(item["filename"], item["subfolder"], item["type"])
                    for entries in outputs.values() if isinstance(entries, list)
                    for item in entries if isinstance(item, dict)
                    and item.get("type") == "output" and item.get("subfolder") == "factory"
                    and matching_video_name(item.get("filename"), expected)}
    except (AttributeError, IndexError, KeyError, TypeError):
        return {"state": "OUTPUT_UNAVAILABLE"}
    if len(locators) != 1:
        return {"state": "OUTPUT_UNAVAILABLE" if not locators else "AMBIGUOUS_OUTPUT"}
    filename, subfolder, kind = next(iter(locators))
    return {"state": "COMPLETE", "output": {"filename": filename, "subfolder": subfolder, "type": kind}}


def reconcile(client: Comfy, attempt: str, shot: dict, prefix: str) -> dict:
    entry = client.history(attempt)
    if entry is not None:
        return _finished(entry, attempt, shot, prefix)
    try:
        queue = client.queue_records()
    except Unavailable:
        return {"state": "UNKNOWN"}
    for key, state in (("queue_running", "RUNNING"), ("queue_pending", "QUEUED")):
        for item in queue[key]:
            if item[1] == attempt:
                if len(item) < 4:
                    return {"state": "UNKNOWN"}
                matches = isinstance(item[3], dict) and item[3].get("factory_shot") == shot
                return {"state": state if matches else "IDENTITY_MISMATCH"}
    # A running request may leave the queue between the first history read and the snapshot.
    entry = client.history(attempt)
    return _finished(entry, attempt, shot, prefix) if entry is not None else {"state": "NOT_FOUND"}


def inspect_attempt(path: Path, port: int) -> dict:
    if not 1 <= port <= 65535:
        raise ValueError("invalid local service port")
    attempt, shot, prefix = read_request(path)
    with Comfy(port) as client:
        result = reconcile(client, attempt, shot, prefix)
    if "output" in result:
        result["view_url"] = f"http://127.0.0.1:{port}/view?{urlencode(result['output'])}"
    return {"prompt_id": attempt, "shot": shot, **result}
