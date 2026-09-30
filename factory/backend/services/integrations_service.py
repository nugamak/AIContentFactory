"""Connections and AI providers as they really are today (Phase 4).

No platform or AI integration is implemented yet, so nothing is reported as
connected. Secrets are never read into responses: for AI keys only the fact
that a credential exists in Windows Credential Manager is reported.
"""

from __future__ import annotations

from typing import Any

import httpx
from sqlalchemy import Engine

from factory.backend.database.base import write_transaction
from factory.backend.jobs.control import read_state, write_state

KEYRING_SERVICE = "AIContentFactory"
ROUTING_KEY = "ai.routing"
ROUTING_MODES = ("LOCAL_FIRST", "CLOUD_FIRST", "LOCAL_ONLY", "CLOUD_ONLY", "HYBRID")
DEFAULT_ROUTING = "CLOUD_FIRST"
OLLAMA_URL = "http://127.0.0.1:11434"

PLATFORMS = [
    {"id": "YOUTUBE", "name": "YouTube", "kind": "platform", "phase": 12,
     "detail": "First publishing platform (AN-4). OAuth arrives with publishing."},
    {"id": "TIKTOK", "name": "TikTok", "kind": "platform", "phase": 15, "detail": "Planned after YouTube."},
    {"id": "INSTAGRAM", "name": "Instagram", "kind": "platform", "phase": 15, "detail": "Planned after YouTube."},
]

CLOUD_PROVIDERS = [
    {"id": "gemini", "name": "Google Gemini", "phase": 5, "planned": True},
    {"id": "openai", "name": "OpenAI", "phase": 5, "planned": True},
    {"id": "anthropic", "name": "Anthropic", "phase": None, "planned": False},
    {"id": "deepseek", "name": "DeepSeek", "phase": None, "planned": False},
    {"id": "qwen", "name": "Qwen", "phase": None, "planned": False},
    {"id": "kimi", "name": "Kimi", "phase": None, "planned": False},
]

LOCAL_PROVIDERS = [
    {"id": "ollama", "name": "Ollama", "phase": None, "planned": False},
    {"id": "llamacpp", "name": "llama.cpp", "phase": None, "planned": False},
]


def key_stored(provider_id: str) -> bool | None:
    """True/False if the credential store answers, None if it is unavailable."""
    try:
        import keyring

        return keyring.get_password(KEYRING_SERVICE, f"{provider_id}_api_key") is not None
    except Exception:  # noqa: BLE001 - no backend (CI, headless Linux) or KeyringError
        return None


def credential_store() -> str:
    try:
        import keyring

        return type(keyring.get_keyring()).__name__
    except Exception:  # noqa: BLE001
        return "unavailable"


def probe_ollama(timeout_s: float = 0.4) -> dict[str, Any]:
    """Is a local Ollama server running? Read-only GET on loopback; nothing is started."""
    try:
        response = httpx.get(f"{OLLAMA_URL}/api/tags", timeout=timeout_s)
        response.raise_for_status()
        models = [m.get("name") for m in response.json().get("models", []) if isinstance(m, dict)]
        return {"running": True, "models": [m for m in models if m][:20]}
    except (httpx.HTTPError, ValueError):
        return {"running": False, "models": []}


def connections(accounts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for platform in PLATFORMS:
        used_by = [a["name"] for a in accounts if platform["id"] in a["platforms"]]
        items.append({**platform, "state": "NOT_CONNECTED", "used_by": used_by, "key_stored": None})
    for provider in CLOUD_PROVIDERS:
        if not provider["planned"]:
            continue
        stored = key_stored(provider["id"])
        items.append({"id": provider["id"], "name": provider["name"], "kind": "ai", "phase": provider["phase"],
                      "state": "NOT_CONNECTED", "used_by": [], "key_stored": stored,
                      "detail": "API key stored in Windows Credential Manager, not verified yet." if stored
                      else "No API key stored. Every AI role runs on the free mock provider."})
    return items


def get_routing(engine: Engine) -> dict[str, Any]:
    with engine.connect() as conn:
        state = read_state(conn, ROUTING_KEY)
    return {"mode": (state or {}).get("mode", DEFAULT_ROUTING), "is_default": state is None,
            "modes": list(ROUTING_MODES)}


def set_routing(engine: Engine, mode: str, *, actor: str = "ui") -> dict[str, Any]:
    if mode not in ROUTING_MODES:
        raise ValueError(f"unknown routing mode {mode!r}")
    with write_transaction(engine) as conn:
        write_state(conn, ROUTING_KEY, {"mode": mode}, actor=actor)
    return get_routing(engine)


def providers(engine: Engine, ai_roles: dict[str, str]) -> dict[str, Any]:
    ollama = probe_ollama()
    roles_by_provider: dict[str, list[str]] = {}
    for role, target in ai_roles.items():
        roles_by_provider.setdefault(target.split(":", 1)[0], []).append(role)
    cloud = [{**p, "key_stored": key_stored(p["id"]) if p["planned"] else None,
              "roles": roles_by_provider.get(p["id"], [])} for p in CLOUD_PROVIDERS]
    local = [
        {**LOCAL_PROVIDERS[0], "detected": ollama["running"], "models": ollama["models"],
         "roles": roles_by_provider.get("ollama", [])},
        {**LOCAL_PROVIDERS[1], "detected": None, "models": [], "roles": roles_by_provider.get("llamacpp", [])},
    ]
    return {"routing": get_routing(engine), "cloud": cloud, "local": local,
            "mock_roles": roles_by_provider.get("mock", [])}
