"""Configuration inheritance resolver (spec §22–23).

GLOBAL DEFAULT → ACCOUNT → [CATEGORY] → [CAMPAIGN] → [ONE-TIME OVERRIDE]

Lower levels override higher ones. Nested tables merge key by key; lists
replace, except the paths in UNION_LIST_PATHS, which are combined. Expired
overrides are ignored, so an account falls back to AUTO_DISCOVERY on its own
when a temporary topic runs out (spec §16).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from factory.backend.config.enums import ConfigLevel
from factory.backend.config.models import UNION_LIST_PATHS, EffectiveConfig, validate_layer_keys
from factory.backend.core.ids import hash_payload

LEVEL_ORDER: tuple[ConfigLevel, ...] = (
    ConfigLevel.GLOBAL,
    ConfigLevel.ACCOUNT,
    ConfigLevel.CATEGORY,
    ConfigLevel.CAMPAIGN,
    ConfigLevel.OVERRIDE,
)


@dataclass(frozen=True)
class ConfigLayer:
    level: ConfigLevel
    entity_id: str
    version: int
    payload: dict[str, Any]
    expires_at: datetime | None = None

    def is_active(self, now: datetime) -> bool:
        return self.expires_at is None or self.expires_at > now


@dataclass(frozen=True)
class ResolvedConfig:
    config: EffectiveConfig
    config_json: dict[str, Any]
    config_hash: str
    snapshot_hash: str
    sources: list[dict[str, Any]] = field(default_factory=list)


class ResolveError(ValueError):
    pass


def _merge(base: dict[str, Any], top: dict[str, Any], path: tuple[str, ...] = ()) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in top.items():
        here = (*path, key)
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value, here)
        elif here in UNION_LIST_PATHS and isinstance(value, list | tuple) and isinstance(result.get(key), list | tuple):
            merged = list(result[key])
            merged.extend(item for item in value if item not in merged)
            result[key] = merged
        else:
            result[key] = copy.deepcopy(value)
    return result


def resolve(layers: list[ConfigLayer], now: datetime) -> ResolvedConfig:
    """Merge layers in level order and validate the result.

    ``now`` must be timezone-aware UTC; it decides which overrides are still active.
    """
    if now.tzinfo is None:
        raise ResolveError("now must be timezone-aware (UTC)")

    counts: dict[ConfigLevel, int] = {}
    for layer in layers:
        counts[layer.level] = counts.get(layer.level, 0) + 1
    for level in (ConfigLevel.GLOBAL, ConfigLevel.ACCOUNT, ConfigLevel.CATEGORY, ConfigLevel.CAMPAIGN):
        if counts.get(level, 0) > 1:
            raise ResolveError(f"at most one {level} layer is allowed")
    if counts.get(ConfigLevel.ACCOUNT, 0) != 1:
        raise ResolveError("exactly one ACCOUNT layer is required")

    ordered = sorted(
        (layer for layer in layers if layer.is_active(now)),
        key=lambda layer: (LEVEL_ORDER.index(layer.level), layer.entity_id),
    )

    merged: dict[str, Any] = {}
    sources: list[dict[str, Any]] = []
    for layer in ordered:
        try:
            validate_layer_keys(layer.payload)
        except ValueError as exc:
            raise ResolveError(f"{layer.level} {layer.entity_id} v{layer.version}: {exc}") from exc
        merged = _merge(merged, layer.payload)
        sources.append(
            {
                "level": str(layer.level),
                "entity_id": layer.entity_id,
                "version": layer.version,
                "payload_hash": hash_payload(layer.payload),
            }
        )

    config = EffectiveConfig.model_validate(merged)
    config_json = config.model_dump(mode="json")
    config_hash = hash_payload(config_json)
    snapshot_hash = hash_payload({"config": config_json, "sources": sources})
    return ResolvedConfig(
        config=config,
        config_json=config_json,
        config_hash=config_hash,
        snapshot_hash=snapshot_hash,
        sources=sources,
    )
