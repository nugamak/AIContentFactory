"""Connections and AI providers as they really are today.

Phase 4.1 architecture (DECISIONS P41-AI, P41-LOCAL):
* AnyModel is the primary cloud AI gateway (an AIProvider implementation).
* Direct providers (Gemini, OpenAI, Anthropic, DeepSeek) are future / optional.
* Local AI is disabled for the initial setup; nothing is probed on page load.
* Platform connections (YouTube, TikTok, Instagram) live on the Connections page.

Secrets are never read into responses: only where a key comes from is reported.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Literal

import httpx
from sqlalchemy import Engine

from factory.backend.ai import budget
from factory.backend.ai.providers import FUTURE_DIRECT_PROVIDERS, FUTURE_LOCAL_PROVIDERS, AnyModelProvider, read_credential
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


async def model_catalog(settings: Settings, provider: Literal["ollama", "anymodel"],
                        transport: httpx.AsyncBaseTransport | None = None) -> dict[str, Any]:
    """One explicit metadata request. Never runs a model or changes routing."""
    headers = {"Accept": "application/json", "Accept-Encoding": "identity"}
    key = None
    if provider == "ollama":
        url, field, model_id = f"{OLLAMA_URL}/api/tags", "models", "name"
    else:
        key = await asyncio.to_thread(read_credential, "anymodel", AnyModelProvider.env_var)
        if not key:
            return {"state": "KEY_REQUIRED"}
        headers["Authorization"] = f"Bearer {key}"
        url, field, model_id = settings.anymodel_base_url.rstrip("/") + "/models", "data", "id"
    try:
        async with asyncio.timeout(6), httpx.AsyncClient(
            trust_env=False, follow_redirects=False, timeout=4, transport=transport,
        ) as client:
            async with client.stream("GET", url, headers=headers) as response:
                if response.status_code in {401, 403}:
                    return {"state": "ACCESS_DENIED"}
                if response.status_code in {404, 405}:
                    return {"state": "UNSUPPORTED"}
                if response.status_code != 200:
                    return {"state": "UNAVAILABLE"}
                if response.headers.get("content-encoding", "identity").lower() != "identity":
                    return {"state": "INVALID_CATALOG"}
                raw = bytearray()
                async for chunk in response.aiter_bytes(chunk_size=16384):
                    raw.extend(chunk)
                    if len(raw) > 512 * 1024:
                        return {"state": "INVALID_CATALOG"}
        payload = json.loads(raw)
        rows = payload.get(field) if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            return {"state": "INVALID_CATALOG"}
        names = []
        for row in rows:
            name = row.get(model_id) if isinstance(row, dict) else None
            if not isinstance(name, str) or not 1 <= len(name) <= 256 or not name.isprintable() or (key and key in name):
                return {"state": "INVALID_CATALOG"}
            names.append(name)
        return {"state": "LISTED", "total": len(rows), "models": names[:20]}
    except (OSError, TimeoutError, httpx.HTTPError):
        return {"state": "UNAVAILABLE"}
    except (ValueError, RecursionError):
        return {"state": "INVALID_CATALOG"}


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
    routing = load_routing_file(settings.configs_dir)
    configured = routing.providers
    # Match the entire provider/model pair. Omit source notes, options and unsafe JS integers.
    prices = {(e.ref.provider_id, e.ref.model_id): e.price for e in routing.catalog.values()}
    for model in view["models"]:
        price = prices.get((model["provider"], model["id"]))
        if price and max(price.input_micros_per_mtok, price.output_micros_per_mtok) < 2**53:
            model["tariff"] = {"currency": price.currency,
                               "input": price.input_micros_per_mtok, "output": price.output_micros_per_mtok}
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
