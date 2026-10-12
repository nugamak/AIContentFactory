"""Connections and AI providers as they really are today.

Phase 4.1 architecture (DECISIONS P41-AI, P41-LOCAL):
* AnyModel is the primary cloud AI gateway (an AIProvider implementation).
* Direct providers (Gemini, OpenAI, Anthropic, DeepSeek) are future / optional.
* Local AI is disabled for the initial setup; nothing is probed on page load.
* Platform connections (YouTube, TikTok, Instagram) live on the Connections page.

Secrets are never read into responses: only where a key comes from is reported.
"""

from __future__ import annotations

from typing import Any

import httpx
from sqlalchemy import Engine

from factory.backend.ai import budget
from factory.backend.ai.providers import FUTURE_DIRECT_PROVIDERS, FUTURE_LOCAL_PROVIDERS, AnyModelProvider
from factory.backend.ai.registry import available
from factory.backend.ai.roles import load_routing_file, routing_view
from factory.backend.database.base import write_transaction
from factory.backend.jobs.control import read_state, write_state
from factory.backend.services import audit
from factory.backend.settings import Settings

ROUTING_KEY = "ai.routing"
ROUTING_MODES = ("CLOUD_ONLY", "CLOUD_FIRST", "HYBRID", "LOCAL_FIRST", "LOCAL_ONLY")
LOCAL_MODES = frozenset({"LOCAL_FIRST", "LOCAL_ONLY", "HYBRID"})
DEFAULT_ROUTING = "CLOUD_ONLY"          # no local model in the initial setup
OLLAMA_URL = "http://127.0.0.1:11434"
BUDGET_TIME_ZONE = "Asia/Tashkent"     # paid-AI cap windows (AN-6 default)

PLATFORMS = [
    {"id": "YOUTUBE", "name": "YouTube", "phase": 12},
    {"id": "TIKTOK", "name": "TikTok", "phase": 15},
    {"id": "INSTAGRAM", "name": "Instagram", "phase": 15},
]


def credential_store() -> str:
    try:
        import keyring

        return type(keyring.get_keyring()).__name__
    except Exception:  # noqa: BLE001
        return "unavailable"


def probe_ollama(timeout_s: float = 0.4) -> dict[str, Any]:
    """Read-only check for a local Ollama server. Not called on page load (local AI is 'later')."""
    try:
        response = httpx.get(f"{OLLAMA_URL}/api/tags", timeout=timeout_s)
        response.raise_for_status()
        models = [m.get("name") for m in response.json().get("models", []) if isinstance(m, dict)]
        return {"running": True, "models": [m for m in models if m][:20]}
    except (httpx.HTTPError, ValueError):
        return {"running": False, "models": []}


def connections(accounts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """External services only. AI credentials are managed on the AI Providers page."""
    return [
        {**p, "kind": "platform", "state": "NOT_CONNECTED",
         "used_by": [a["name"] for a in accounts if p["id"] in a["platforms"]]}
        for p in PLATFORMS
    ]


def get_routing_mode(engine: Engine) -> dict[str, Any]:
    with engine.connect() as conn:
        state = read_state(conn, ROUTING_KEY)
    mode = (state or {}).get("mode", DEFAULT_ROUTING)
    return {"mode": mode, "is_default": state is None, "modes": list(ROUTING_MODES),
            "local_modes": sorted(LOCAL_MODES), "local_configured": False}


def set_routing_mode(engine: Engine, mode: str, *, actor: str) -> dict[str, Any]:
    """Audited command (§123A): the mode and its audit row are written in one transaction."""
    audit.check_actor(actor)
    if mode not in ROUTING_MODES:
        raise ValueError(f"unknown routing mode {mode!r}")
    with write_transaction(engine) as conn:
        before = (read_state(conn, ROUTING_KEY) or {}).get("mode")     # None = never set, the default applies
        if before != mode:
            write_state(conn, ROUTING_KEY, {"mode": mode}, actor=actor)
            audit.record(conn, actor=actor, action="ai.routing_mode.set", entity_type="AI_ROUTING",
                         entity_id="mode", detail={"from": before, "to": mode})
    return get_routing_mode(engine)


def roles_view(settings: Settings, engine: Engine) -> dict[str, Any]:
    """Role routing with each provider instance marked available or not in this installation."""
    view = routing_view(engine, settings.configs_dir)
    configured = load_routing_file(settings.configs_dir).providers
    for p in view["providers"]:
        cfg = configured.get(p["id"])
        p["available"] = bool(cfg and available(settings, cfg))
    return view


def paid_ai(engine: Engine) -> dict[str, Any]:
    policy = budget.read_policy(engine, BUDGET_TIME_ZONE)
    with engine.connect() as conn:
        spent = budget.usage(conn, policy)
    return {"policy": policy.public(), "usage": spent,
            "beta_caps": {"daily": budget.BETA_DAILY.public(), "monthly": budget.BETA_MONTHLY.public()}}


def providers(settings: Settings, engine: Engine) -> dict[str, Any]:
    from factory.backend.discovery.service import youtube_status

    gateway = AnyModelProvider(settings.anymodel_base_url)
    paid = paid_ai(engine)
    return {
        "gateway": gateway.status().public(),
        "routing_mode": get_routing_mode(engine),
        "roles": roles_view(settings, engine),
        "direct": [{**p, "state": "DISABLED", "optional": True} for p in FUTURE_DIRECT_PROVIDERS],
        "local": [{**p, "state": "NOT_CONFIGURED"} for p in FUTURE_LOCAL_PROVIDERS],
        "credential_store": credential_store(),
        "paid_calls_enabled": paid["policy"]["enabled"],   # FA-BUDGET: off with caps 0 until a person changes it
        "paid_ai": paid,
        "youtube": youtube_status(engine, settings),
    }
