"""AI provider abstraction and the AnyModel gateway (Phase 4.1: configuration only).

Pipeline code never talks to a provider directly: it asks the router for a
ROLE (roles.py), and the router picks a provider + model. AnyModel is the
first production gateway, but it is just one AIProvider implementation;
direct providers (Gemini, OpenAI, Anthropic, DeepSeek), another
OpenAI-compatible gateway or a local server can be added the same way.

Secrets: the API key lives in Windows Credential Manager (keyring) or, for
CI / servers, in the ANYMODEL_API_KEY environment variable. It is read only
at call time and is never returned, logged or stored in the database.
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import StrEnum

KEYRING_SERVICE = "AIContentFactory"


class CredentialSource(StrEnum):
    KEYRING = "KEYRING"
    ENVIRONMENT = "ENVIRONMENT"
    NONE = "NONE"
    UNAVAILABLE = "UNAVAILABLE"   # the credential store could not be read


class ProviderState(StrEnum):
    CONNECTED = "CONNECTED"
    NOT_CONNECTED = "NOT_CONNECTED"
    AUTH_REQUIRED = "AUTH_REQUIRED"
    DEGRADED = "DEGRADED"
    DISABLED = "DISABLED"


@dataclass(frozen=True)
class ProviderStatus:
    id: str
    name: str
    kind: str                      # "gateway" | "direct" | "local"
    base_url: str | None
    state: ProviderState
    credential: CredentialSource
    detail: str

    def public(self) -> dict[str, object]:
        """Safe to send to the UI: never contains a secret."""
        return {
            "id": self.id, "name": self.name, "kind": self.kind, "base_url": self.base_url,
            "state": self.state.value, "credential": self.credential.value, "detail": self.detail,
        }


class AIProvider(ABC):
    """One way to reach models. Implementations must never expose the secret."""

    id: str
    name: str
    kind: str

    @abstractmethod
    def status(self) -> ProviderStatus: ...


def keyring_username(provider_id: str) -> str:
    return f"{provider_id}_api_key"


def credential_source(provider_id: str, env_var: str) -> CredentialSource:
    """Where a key would come from, checked without keeping the value."""
    if os.environ.get(env_var):
        return CredentialSource.ENVIRONMENT
    try:
        import keyring

        stored = keyring.get_password(KEYRING_SERVICE, keyring_username(provider_id))
    except Exception:  # noqa: BLE001 - no backend on headless Linux / CI
        return CredentialSource.UNAVAILABLE
    return CredentialSource.KEYRING if stored else CredentialSource.NONE


def store_credential(provider_id: str, secret: str) -> None:
    import keyring

    keyring.set_password(KEYRING_SERVICE, keyring_username(provider_id), secret)


def delete_credential(provider_id: str) -> bool:
    import keyring
    from keyring.errors import PasswordDeleteError

    try:
        keyring.delete_password(KEYRING_SERVICE, keyring_username(provider_id))
        return True
    except PasswordDeleteError:
        return False


class AnyModelProvider(AIProvider):
    """AnyModel: an OpenAI-compatible gateway to many vendors' models."""

    id = "anymodel"
    name = "AnyModel"
    kind = "gateway"
    env_var = "ANYMODEL_API_KEY"

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")

    def status(self) -> ProviderStatus:
        source = credential_source(self.id, self.env_var)
        # "Connected" needs a verified test call, which arrives with Phase 5.
        # A stored key alone is not a verified connection.
        state = ProviderState.NOT_CONNECTED
        detail = {
            CredentialSource.KEYRING: "Key stored in Windows Credential Manager, not verified yet.",
            CredentialSource.ENVIRONMENT: "Key provided by the ANYMODEL_API_KEY environment variable, not verified yet.",
            CredentialSource.NONE: "No API key stored.",
            CredentialSource.UNAVAILABLE: "The credential store is not available on this machine.",
        }[source]
        return ProviderStatus(self.id, self.name, self.kind, self.base_url, state, source, detail)


# Direct providers are optional and not implemented; listed so the UI can show
# them as "future / optional" without making them look required.
FUTURE_DIRECT_PROVIDERS = [
    {"id": "gemini", "name": "Gemini Direct"},
    {"id": "openai", "name": "OpenAI Direct"},
    {"id": "anthropic", "name": "Anthropic Direct"},
    {"id": "deepseek", "name": "DeepSeek Direct"},
]

# Local AI is disabled for the initial setup (DECISIONS P41-LOCAL). Nothing is
# probed on page load; the abstraction stays for later.
FUTURE_LOCAL_PROVIDERS = [
    {"id": "ollama", "name": "Ollama"},
    {"id": "llamacpp", "name": "llama.cpp"},
]
