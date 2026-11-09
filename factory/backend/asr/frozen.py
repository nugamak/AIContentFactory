"""By-value ASR configuration for newly activated runs; effective pin/history stay separate."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import ValidationError

from factory.backend.asr.config import AsrConfig, asr_config
from factory.backend.core.ids import hash_payload

RUN_SCHEMA = 3
SNAPSHOT_KEY = "asr_config"


class FrozenAsrInvalid(ValueError):
    """Missing or corrupt activation snapshot; never substitute current TOML."""


def freeze(config: AsrConfig) -> dict[str, Any]:
    payload = config.model_dump(mode="json")
    return {"schema": 1, "payload": payload, "sha256": hash_payload(payload)}


def for_run(snapshot: Any, configs_dir: Path) -> AsrConfig:
    if not isinstance(snapshot, dict):
        raise FrozenAsrInvalid("the run configuration is missing")
    schema = snapshot.get("schema")
    if schema is not None and (type(schema) is not int or schema not in (1, 2, RUN_SCHEMA)):
        raise FrozenAsrInvalid("the run configuration schema is unsupported")
    if SNAPSHOT_KEY not in snapshot and schema != RUN_SCHEMA:
        # Compatibility for explicitly constructed pre-activation runs. Finalize never
        # creates these and never activates legacy development rows on replay.
        return asr_config(configs_dir)
    block = snapshot.get(SNAPSHOT_KEY)
    if not isinstance(block, dict) or set(block) != {"schema", "payload", "sha256"}:
        raise FrozenAsrInvalid("the frozen ASR block is missing or malformed")
    if type(block["schema"]) is not int or block["schema"] != 1:
        raise FrozenAsrInvalid("the frozen ASR schema is unsupported")
    payload = block["payload"]
    if not isinstance(payload, dict) or block["sha256"] != hash_payload(payload):
        raise FrozenAsrInvalid("the frozen ASR identity does not match its payload")
    try:
        config = AsrConfig.model_validate(payload)
    except (ValidationError, ValueError):
        raise FrozenAsrInvalid("the frozen ASR payload is invalid") from None
    if config.model_dump(mode="json") != payload:
        raise FrozenAsrInvalid("the frozen ASR payload is not a full canonical configuration")
    return config
