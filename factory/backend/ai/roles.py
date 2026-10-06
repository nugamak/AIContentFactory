"""AI role routing: pipeline code asks for a role; this module says which model serves it.

Defaults come from configs/ai_routing.toml; edits made in the Control Center
are stored in the database (system_state "ai.role_routing") and win over the
file. No model ID and no price is hard-coded in pipeline logic. Edits go
through ``set_role_model`` only, which writes an audit row with them (§123A).
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from sqlalchemy import Engine

from factory.backend.database.base import write_transaction
from factory.backend.jobs.control import read_state, write_state
from factory.backend.services import audit

ROUTING_FILE = "ai_routing.toml"
STATE_KEY = "ai.role_routing"
MODEL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,39}/[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")


class AIRole(StrEnum):
    BULK_FILTER = "BULK_FILTER"
    SECOND_FILTER = "SECOND_FILTER"
    PRIMARY_ANALYSIS = "PRIMARY_ANALYSIS"
    FINAL_REVIEW = "FINAL_REVIEW"
    TIE_BREAKER = "TIE_BREAKER"
    VISION_ANALYSIS = "VISION_ANALYSIS"
    CONTENT_SAFETY = "CONTENT_SAFETY"


# What a model must be able to do to serve a role (checked for catalogued models).
REQUIRED_CAPABILITY: dict[AIRole, str] = {
    AIRole.BULK_FILTER: "text",
    AIRole.SECOND_FILTER: "text",
    AIRole.PRIMARY_ANALYSIS: "text",
    AIRole.FINAL_REVIEW: "text",
    AIRole.TIE_BREAKER: "text",
    AIRole.VISION_ANALYSIS: "vision",
    AIRole.CONTENT_SAFETY: "safety",
}


class RoutingError(ValueError):
    pass


@dataclass(frozen=True)
class RoutingFile:
    gateway: str
    roles: dict[AIRole, str]
    models: dict[str, dict[str, Any]]


def load_routing_file(configs_dir: Path) -> RoutingFile:
    data = tomllib.loads((configs_dir / ROUTING_FILE).read_text(encoding="utf-8"))
    roles_raw = data.get("roles", {})
    unknown = set(roles_raw) - {r.value for r in AIRole}
    if unknown:
        raise RoutingError(f"unknown AI roles in {ROUTING_FILE}: {', '.join(sorted(unknown))}")
    missing = {r.value for r in AIRole} - set(roles_raw)
    if missing:
        raise RoutingError(f"{ROUTING_FILE} has no model for: {', '.join(sorted(missing))}")
    roles = {AIRole(k): str(v) for k, v in roles_raw.items()}
    for role, model in roles.items():
        _check_model_id(model, role)
    models = {k: dict(v) for k, v in data.get("models", {}).items()}
    return RoutingFile(gateway=str(data.get("gateway", {}).get("primary", "anymodel")), roles=roles, models=models)


def _check_model_id(model: str, role: AIRole) -> None:
    if not MODEL_ID_RE.match(model):
        raise RoutingError(f"{role}: model ID must look like 'vendor/model', got {model!r}")


def _overrides(engine: Engine) -> dict[str, str]:
    with engine.connect() as conn:
        return dict(read_state(conn, STATE_KEY) or {})


def resolve_routing(engine: Engine, configs_dir: Path) -> dict[AIRole, str]:
    """The model for every role: file defaults, then saved overrides."""
    base = load_routing_file(configs_dir)
    routing = dict(base.roles)
    for role, model in _overrides(engine).items():
        if role in AIRole.__members__:
            routing[AIRole(role)] = model
    return routing


def model_for(engine: Engine, configs_dir: Path, role: AIRole) -> tuple[str, str]:
    """(provider id, model id) for a role. The only entry point pipeline code uses."""
    base = load_routing_file(configs_dir)
    return base.gateway, resolve_routing(engine, configs_dir)[role]


def routing_view(engine: Engine, configs_dir: Path) -> dict[str, Any]:
    base = load_routing_file(configs_dir)
    overrides = _overrides(engine)
    current = resolve_routing(engine, configs_dir)
    return {
        "gateway": base.gateway,
        "roles": [
            {
                "role": role.value,
                "model": current[role],
                "label": base.models.get(current[role], {}).get("label"),
                "default_model": base.roles[role],
                "overridden": role.value in overrides,
                "required_capability": REQUIRED_CAPABILITY[role],
            }
            for role in AIRole
        ],
        "models": [
            {"id": model_id, "label": meta.get("label", model_id), "capabilities": list(meta.get("capabilities", []))}
            for model_id, meta in base.models.items()
        ],
    }


def set_role_model(engine: Engine, configs_dir: Path, role: str, model: str | None, *, actor: str) -> dict[str, Any]:
    """Point a role at a model; model=None restores the file default.

    Audited command (§123A): the override and its audit row are written in
    one transaction, and only when the saved override changes. A rejected
    request writes nothing.
    """
    audit.check_actor(actor)
    try:
        ai_role = AIRole(role)
    except ValueError as exc:
        raise RoutingError(f"unknown AI role {role!r}") from exc
    base = load_routing_file(configs_dir)
    default = base.roles[ai_role]
    override: str | None = None              # None = the file default
    if model is not None and model != default:
        model = model.strip()
        _check_model_id(model, ai_role)
        known = base.models.get(model)
        needed = REQUIRED_CAPABILITY[ai_role]
        if known is not None and needed not in known.get("capabilities", []):
            raise RoutingError(f"{known.get('label', model)} cannot serve {ai_role}: it lacks '{needed}'")
        override = model
    with write_transaction(engine) as conn:
        overrides = dict(read_state(conn, STATE_KEY) or {})
        before = overrides.get(ai_role.value)
        if override != before:
            if override is None:
                overrides.pop(ai_role.value)
            else:
                overrides[ai_role.value] = override
            write_state(conn, STATE_KEY, overrides, actor=actor)
            audit.record(conn, actor=actor, action="ai.role_model.set", entity_type="AI_ROLE",
                         entity_id=ai_role.value,
                         detail={"from": before or default, "to": override or default, "default": default,
                                 "overridden": override is not None})
    return routing_view(engine, configs_dir)
