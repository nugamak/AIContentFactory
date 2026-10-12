"""AI role routing and the chat Model Catalog: pipeline code asks for a role; this module says who serves it.

    AIRole -> RoleRouter -> ModelRef(provider_id, model_id) (+ ordered fallbacks)

Defaults, provider instances, fallbacks and the catalog come from
configs/ai_routing.toml (a versioned repository file, spec §45C; no catalog
tables). A role's primary model can be changed in the Control Center: that
override is stored in the database (system_state "ai.role_routing"), wins over
the file and goes through ``set_role_model`` only, which writes an audit row
with it (§123A, P42-AUDIT). No model ID and no price is hard-coded in
pipeline logic, and no model ID is parsed to find its provider (FA-CHAT).
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from sqlalchemy import Engine

from factory.backend.ai.contract import MODEL_ID_RE, PROVIDER_ID_RE, ModelRef
from factory.backend.core.money import CURRENCY_RE, INT64_MAX
from factory.backend.database.base import write_transaction
from factory.backend.jobs.control import read_state, write_state
from factory.backend.services import audit

ROUTING_FILE = "ai_routing.toml"
STATE_KEY = "ai.role_routing"
PROVIDER_KINDS = frozenset({"openai_compatible", "mock"})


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


# "youtube" is the YouTube key's keyring entry (youtube_api_key).
RESERVED_PROVIDER_IDS = frozenset({"youtube"})
DEFAULT_ENV_VAR = "ANYMODEL_API_KEY"     # applies to the instance "anymodel" only (P5-CRED-INSTANCE)


class RoutingError(ValueError):
    pass


@dataclass(frozen=True)
class ProviderConfig:
    id: str
    kind: str
    label: str
    paid: bool
    options: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Price:
    """Per million tokens, in micros of ``currency`` (spec §125A). Only what the file states."""

    input_micros_per_mtok: int
    output_micros_per_mtok: int
    currency: str
    source: str


@dataclass(frozen=True)
class CatalogEntry:
    ref: ModelRef
    label: str
    capabilities: tuple[str, ...]
    structured_output: bool = False
    context_tokens: int | None = None
    max_output_tokens: int | None = None
    price: Price | None = None
    status: str = "active"            # active | deprecated
    options: dict[str, Any] = field(default_factory=dict)   # provider-specific, e.g. mock behaviour


@dataclass(frozen=True)
class Route:
    role: AIRole
    primary: ModelRef
    fallbacks: tuple[ModelRef, ...] = ()

    def refs(self) -> tuple[ModelRef, ...]:
        return (self.primary, *self.fallbacks)


@dataclass(frozen=True)
class RoutingFile:
    gateway: str
    providers: dict[str, ProviderConfig]
    roles: dict[AIRole, ModelRef]
    fallbacks: dict[AIRole, tuple[ModelRef, ...]]
    catalog: dict[ModelRef, CatalogEntry]

    def entry(self, ref: ModelRef) -> CatalogEntry | None:
        return self.catalog.get(ref)


# -- loading the file -------------------------------------------------------------


def _ref(value: Any, gateway: str, where: str) -> ModelRef:
    """A role entry: a plain model ID (served by the gateway instance) or {provider, model}."""
    try:
        if isinstance(value, str):
            return ModelRef(gateway, value)
        if isinstance(value, dict) and set(value) == {"provider", "model"}:
            return ModelRef(str(value["provider"]), str(value["model"]))
    except ValueError as exc:
        raise RoutingError(f"{where}: {exc}") from exc
    raise RoutingError(f"{where}: expected a model ID or {{ provider, model }}, got {value!r}")


def _price(meta: dict[str, Any], where: str) -> Price | None:
    keys = ("input_price_micros_per_mtok", "output_price_micros_per_mtok", "price_currency", "price_source")
    present = [k for k in keys if k in meta]
    if not present:
        return None
    if len(present) != len(keys):
        raise RoutingError(f"{where}: a price needs all of {', '.join(keys)}")
    amounts = (meta["input_price_micros_per_mtok"], meta["output_price_micros_per_mtok"])
    if any(isinstance(a, bool) or not isinstance(a, int) or not 0 <= a <= INT64_MAX for a in amounts):
        raise RoutingError(f"{where}: prices are integer micros per million tokens")
    if not isinstance(meta["price_currency"], str) or not CURRENCY_RE.fullmatch(meta["price_currency"]):
        raise RoutingError(f"{where}: price_currency must be an ISO 4217 code")
    return Price(amounts[0], amounts[1], meta["price_currency"], str(meta["price_source"]))


def _catalog_entry(ref: ModelRef, meta: dict[str, Any]) -> CatalogEntry:
    where = f"catalog.{ref.provider_id}.{ref.model_id!r}"
    known = {"label", "capabilities", "structured_output", "context_tokens", "max_output_tokens", "status",
             "input_price_micros_per_mtok", "output_price_micros_per_mtok", "price_currency", "price_source",
             "options"}
    unknown = set(meta) - known
    if unknown:
        raise RoutingError(f"{where}: unknown keys {', '.join(sorted(unknown))}")
    status = str(meta.get("status", "active"))
    if status not in ("active", "deprecated"):
        raise RoutingError(f"{where}: status must be active or deprecated")
    return CatalogEntry(
        ref=ref, label=str(meta.get("label", ref.model_id)),
        capabilities=tuple(str(c) for c in meta.get("capabilities", [])),
        structured_output=bool(meta.get("structured_output", False)),
        context_tokens=meta.get("context_tokens"), max_output_tokens=meta.get("max_output_tokens"),
        price=_price(meta, where), status=status, options=dict(meta.get("options", {})),
    )


def load_routing_file(configs_dir: Path) -> RoutingFile:
    data = tomllib.loads((configs_dir / ROUTING_FILE).read_text(encoding="utf-8"))
    gateway = str(data.get("gateway", {}).get("primary", "anymodel"))

    providers: dict[str, ProviderConfig] = {}
    for pid, meta in data.get("providers", {}).items():
        if not PROVIDER_ID_RE.fullmatch(pid):
            raise RoutingError(f"providers.{pid}: not a valid provider instance ID")
        if pid in RESERVED_PROVIDER_IDS:
            raise RoutingError(f"providers.{pid}: this ID is reserved (its keyring entry belongs to another credential)")
        kind = str(meta.get("kind", ""))
        if kind not in PROVIDER_KINDS:
            raise RoutingError(f"providers.{pid}: unknown kind {kind!r}")
        options = {k: v for k, v in meta.items() if k not in ("kind", "label", "paid")}
        providers[pid] = ProviderConfig(pid, kind, str(meta.get("label", pid)), bool(meta.get("paid", True)), options)
    seen_env: dict[str, str] = {}
    for pid, cfg in providers.items():
        env_var = cfg.options.get("env_var")
        if env_var is None and pid == "anymodel" and cfg.kind == "openai_compatible":
            env_var = DEFAULT_ENV_VAR                 # the default the registry applies to the gateway instance
        if isinstance(env_var, str) and env_var:
            if env_var in seen_env:
                raise RoutingError(f"providers.{pid}: env_var {env_var!r} is already used by providers.{seen_env[env_var]}")
            seen_env[env_var] = pid
    if gateway not in providers:
        raise RoutingError(f"gateway.primary names an unconfigured provider: {gateway!r}")

    catalog: dict[ModelRef, CatalogEntry] = {}
    for pid, models in data.get("catalog", {}).items():
        if pid not in providers:
            raise RoutingError(f"catalog.{pid}: no such provider instance")
        for model_id, meta in models.items():
            ref = _ref({"provider": pid, "model": model_id}, gateway, f"catalog.{pid}")
            catalog[ref] = _catalog_entry(ref, dict(meta))

    roles_raw = data.get("roles", {})
    unknown = set(roles_raw) - {r.value for r in AIRole}
    if unknown:
        raise RoutingError(f"unknown AI roles in {ROUTING_FILE}: {', '.join(sorted(unknown))}")
    missing = {r.value for r in AIRole} - set(roles_raw)
    if missing:
        raise RoutingError(f"{ROUTING_FILE} has no model for: {', '.join(sorted(missing))}")
    roles = {AIRole(k): _ref(v, gateway, f"roles.{k}") for k, v in roles_raw.items()}

    fallbacks_raw = data.get("fallbacks", {})
    unknown = set(fallbacks_raw) - {r.value for r in AIRole}
    if unknown:
        raise RoutingError(f"unknown AI roles in fallbacks: {', '.join(sorted(unknown))}")
    fallbacks = {AIRole(k): tuple(_ref(v, gateway, f"fallbacks.{k}") for v in vs) for k, vs in fallbacks_raw.items()}

    routing = RoutingFile(gateway, providers, roles, fallbacks, catalog)
    for role, ref in roles.items():
        _check_ref(routing, role, ref)
    for role, refs in fallbacks.items():
        for ref in refs:
            _check_ref(routing, role, ref)       # each fallback passes the primary's capability check (FA-CHAT)
    return routing


def _check_ref(routing: RoutingFile, role: AIRole, ref: ModelRef) -> None:
    if ref.provider_id not in routing.providers:
        raise RoutingError(f"{role}: no provider instance called {ref.provider_id!r}")
    known = routing.entry(ref)
    needed = REQUIRED_CAPABILITY[role]
    if known is not None and needed not in known.capabilities:
        raise RoutingError(f"{known.label} cannot serve {role}: it lacks '{needed}'")


# -- saved overrides ----------------------------------------------------------------


def _overrides(engine: Engine) -> dict[str, Any]:
    with engine.connect() as conn:
        return dict(read_state(conn, STATE_KEY) or {})


def _saved_ref(value: Any, gateway: str) -> ModelRef | None:
    """A saved override: Phase 4.2 stored a bare model ID (the gateway's); Phase 5 stores {provider, model}."""
    try:
        return _ref(value, gateway, "saved override")
    except RoutingError:
        return None                      # an unreadable old value never breaks routing: the file default applies


def _encode(ref: ModelRef) -> dict[str, str]:
    return {"provider": ref.provider_id, "model": ref.model_id}


def resolve_routing(engine: Engine, configs_dir: Path) -> dict[AIRole, ModelRef]:
    """The primary model for every role: file defaults, then saved overrides."""
    base = load_routing_file(configs_dir)
    routing = dict(base.roles)
    for role, value in _overrides(engine).items():
        ref = _saved_ref(value, base.gateway)
        if role in AIRole.__members__ and ref is not None and ref.provider_id in base.providers:
            routing[AIRole(role)] = ref
    return routing


def route_for(engine: Engine, configs_dir: Path, role: AIRole) -> Route:
    """RoleRouter: the primary ModelRef and its ordered fallbacks. The only entry point pipeline code uses."""
    base = load_routing_file(configs_dir)
    return Route(role, resolve_routing(engine, configs_dir)[role], base.fallbacks.get(role, ()))


def model_for(engine: Engine, configs_dir: Path, role: AIRole) -> ModelRef:
    return route_for(engine, configs_dir, role).primary


def routing_view(engine: Engine, configs_dir: Path) -> dict[str, Any]:
    base = load_routing_file(configs_dir)
    overrides = _overrides(engine)
    current = resolve_routing(engine, configs_dir)

    def label(ref: ModelRef) -> str | None:
        entry = base.entry(ref)
        return entry.label if entry else None

    return {
        "gateway": base.gateway,
        "providers": [{"id": p.id, "label": p.label, "kind": p.kind, "paid": p.paid} for p in base.providers.values()],
        "roles": [
            {
                "role": role.value,
                "provider": current[role].provider_id,
                "model": current[role].model_id,
                "label": label(current[role]),
                "default_provider": base.roles[role].provider_id,
                "default_model": base.roles[role].model_id,
                "overridden": role.value in overrides and current[role] != base.roles[role],
                "required_capability": REQUIRED_CAPABILITY[role],
                "fallbacks": [{**_encode(r), "label": label(r)} for r in base.fallbacks.get(role, ())],
            }
            for role in AIRole
        ],
        "models": [
            {"provider": e.ref.provider_id, "id": e.ref.model_id, "label": e.label,
             "capabilities": list(e.capabilities), "status": e.status,
             "paid": base.providers[e.ref.provider_id].paid, "priced": e.price is not None}
            for e in base.catalog.values()
        ],
    }


def set_role_model(engine: Engine, configs_dir: Path, role: str, model: str | None, *, actor: str,
                   provider: str | None = None) -> dict[str, Any]:
    """Point a role at a model; model=None restores the file default.

    ``provider`` names the provider instance; without it the gateway instance
    is meant (the Phase 4.1 form). Audited command (§123A): the override and
    its audit row are written in one transaction, and only when the saved
    override changes. A rejected request writes nothing.
    """
    audit.check_actor(actor)
    try:
        ai_role = AIRole(role)
    except ValueError as exc:
        raise RoutingError(f"unknown AI role {role!r}") from exc
    base = load_routing_file(configs_dir)
    default = base.roles[ai_role]
    target: ModelRef | None = None              # None = the file default
    if model is not None:
        try:
            ref = ModelRef(provider or base.gateway, model.strip())
        except ValueError as exc:
            raise RoutingError(f"{ai_role}: {exc}") from exc
        _check_ref(base, ai_role, ref)
        target = None if ref == default else ref
    with write_transaction(engine) as conn:
        overrides = dict(read_state(conn, STATE_KEY) or {})
        before = _saved_ref(overrides.get(ai_role.value), base.gateway) if ai_role.value in overrides else None
        if target != before:
            if target is None:
                overrides.pop(ai_role.value)
            else:
                overrides[ai_role.value] = _encode(target)
            write_state(conn, STATE_KEY, overrides, actor=actor)
            was, now = before or default, target or default
            audit.record(conn, actor=actor, action="ai.role_model.set", entity_type="AI_ROLE",
                         entity_id=ai_role.value,
                         detail={"from": was.model_id, "to": now.model_id, "default": default.model_id,
                                 "from_provider": was.provider_id, "to_provider": now.provider_id,
                                 "default_provider": default.provider_id, "overridden": target is not None})
    return routing_view(engine, configs_dir)
