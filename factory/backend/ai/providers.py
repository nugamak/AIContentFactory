"""Provider credentials and status, and the AnyModel chat adapter.

Pipeline code never talks to a provider directly: it asks the router for a
ROLE (roles.py), gets a ModelRef, and the ProviderRegistry (registry.py)
hands it the configured ChatModelProvider instance (contract.py). AnyModel
is ONE provider instance behind that contract (DECISIONS FA-CHAT); direct
providers, another OpenAI-compatible gateway or a local server are added
as other instances the same way.

Secrets: the API key lives in Windows Credential Manager (keyring) or, for
CI / servers, in the ANYMODEL_API_KEY environment variable. It is read only
at call time and is never returned, logged or stored in the database.
"""

from __future__ import annotations

import os
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

import httpx

from factory.backend.ai.contract import (
    CallOutcome,
    ChatModelProvider,
    ChatRequest,
    ChatResult,
    ChatUsage,
    FailureKind,
    ModelRef,
    ProviderCallError,
)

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
    """The credential belongs to the provider INSTANCE (P5-CRED-INSTANCE); ``anymodel`` stays ``anymodel_api_key``."""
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


def read_credential(provider_id: str, env_var: str) -> str | None:
    """The secret itself, read at call time only. Never logged, stored or returned."""
    value = os.environ.get(env_var)
    if value:
        return value
    try:
        import keyring

        return keyring.get_password(KEYRING_SERVICE, keyring_username(provider_id)) or None
    except Exception:  # noqa: BLE001 - no credential store: no key
        return None


# HTTP statuses that prove the provider did not do (or bill) the work.
_DEFINITE_STATUS: dict[int, FailureKind] = {
    400: FailureKind.REJECTED, 401: FailureKind.AUTH, 402: FailureKind.REJECTED, 403: FailureKind.AUTH,
    404: FailureKind.REJECTED, 409: FailureKind.REJECTED, 413: FailureKind.REJECTED, 422: FailureKind.REJECTED,
    429: FailureKind.RATE_LIMITED, 503: FailureKind.UNAVAILABLE, 529: FailureKind.UNAVAILABLE,
}


def classify_http_status(status: int) -> tuple[CallOutcome, FailureKind]:
    """A 5xx other than "unavailable" may have run (and billed) upstream: unknown, never a free retry."""
    if status in _DEFINITE_STATUS:
        return CallOutcome.DEFINITE_FAILURE, _DEFINITE_STATUS[status]
    if 400 <= status < 500:
        return CallOutcome.DEFINITE_FAILURE, FailureKind.REJECTED
    return CallOutcome.OUTCOME_UNKNOWN, FailureKind.SERVER_ERROR


class AnyModelProvider(AIProvider, ChatModelProvider):
    """AnyModel: an OpenAI-compatible gateway to many vendors' models. One provider instance.

    One ``complete`` = at most ONE HTTP POST. The transport has retries=0
    and nothing here retries: a timeout after sending is OUTCOME_UNKNOWN,
    never "failed, try again" (spec §91A).
    """

    id = "anymodel"
    name = "AnyModel"
    kind = "gateway"
    env_var = "ANYMODEL_API_KEY"

    def __init__(self, base_url: str, *, instance_id: str = "anymodel", label: str = "AnyModel", paid: bool = True,
                 env_var: str = "ANYMODEL_API_KEY", timeout_s: float = 60.0,
                 transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.instance_id = instance_id
        self.label = label
        self.paid = paid
        self.env_var = env_var
        self.timeout = httpx.Timeout(timeout_s, connect=10.0)
        self._transport = transport

    def status(self) -> ProviderStatus:
        source = credential_source(self.instance_id, self.env_var)
        # A stored key alone is not a verified connection.
        state = ProviderState.NOT_CONNECTED
        detail = {
            CredentialSource.KEYRING: "Key stored in Windows Credential Manager, not verified yet.",
            CredentialSource.ENVIRONMENT: f"Key provided by the {self.env_var} environment variable, not verified yet.",
            CredentialSource.NONE: "No API key stored.",
            CredentialSource.UNAVAILABLE: "The credential store is not available on this machine.",
        }[source]
        return ProviderStatus(self.instance_id, self.name, self.kind, self.base_url, state, source, detail)

    def credential_ready(self) -> bool:
        return credential_source(self.instance_id, self.env_var) in (CredentialSource.KEYRING, CredentialSource.ENVIRONMENT)

    def _body(self, model_id: str, request: ChatRequest, structured: bool) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": model_id,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "max_tokens": request.max_output_tokens,
            "temperature": request.temperature,
            "stream": False,
        }
        if request.response_schema is not None:
            # A hint only; the Factory validates the answer itself (spec §47).
            body["response_format"] = (
                {"type": "json_schema", "json_schema": {"name": (request.schema_id or "result").replace(".", "_"),
                                                        "schema": request.response_schema}}
                if structured else {"type": "json_object"}
            )
        return body

    def complete(self, model_id: str, request: ChatRequest, *, structured_output: bool = False) -> ChatResult:
        self.refuse_tools(request)
        key = read_credential(self.instance_id, self.env_var)
        if not key:
            raise ProviderCallError(CallOutcome.DEFINITE_FAILURE, FailureKind.NO_CREDENTIAL, "no AnyModel API key")
        transport = self._transport or httpx.HTTPTransport(retries=0)
        started = time.monotonic()
        try:
            with httpx.Client(transport=transport, timeout=self.timeout, follow_redirects=False) as client:
                response = client.post(
                    f"{self.base_url}/chat/completions",
                    json=self._body(model_id, request, structured_output),
                    headers={"Authorization": f"Bearer {key}", "Accept": "application/json"},
                )
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout, httpx.UnsupportedProtocol) as exc:
            # The connection was never established: nothing was sent.
            raise ProviderCallError(CallOutcome.DEFINITE_FAILURE, FailureKind.NOT_CONNECTED,
                                    f"could not connect to AnyModel ({type(exc).__name__})") from None
        except httpx.TimeoutException as exc:
            raise ProviderCallError(CallOutcome.OUTCOME_UNKNOWN, FailureKind.TIMEOUT,
                                    f"no answer from AnyModel in time ({type(exc).__name__})") from None
        except httpx.HTTPError as exc:
            raise ProviderCallError(CallOutcome.OUTCOME_UNKNOWN, FailureKind.TRANSPORT,
                                    f"the connection to AnyModel broke ({type(exc).__name__})") from None
        finally:
            del key
        if response.status_code != 200:
            outcome, kind = classify_http_status(response.status_code)
            raise ProviderCallError(outcome, kind, f"AnyModel answered HTTP {response.status_code}",
                                    http_status=response.status_code)
        return self._result(model_id, response, int((time.monotonic() - started) * 1000))

    def _result(self, model_id: str, response: httpx.Response, _latency_ms: int) -> ChatResult:
        try:
            data = response.json()
            choice = data["choices"][0]
            text = choice["message"]["content"]
            if not isinstance(text, str):
                raise TypeError("content is not text")
        except (ValueError, KeyError, IndexError, TypeError):
            # The provider answered (and may have billed) but not with a chat completion.
            raise ProviderCallError(CallOutcome.DEFINITE_FAILURE, FailureKind.BAD_RESPONSE,
                                    "AnyModel's answer is not a chat completion", http_status=200) from None
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        tokens_in, tokens_out = usage.get("prompt_tokens"), usage.get("completion_tokens")
        served = data.get("model") if isinstance(data.get("model"), str) else None
        response_id = data.get("id") if isinstance(data.get("id"), str) else None
        finish = choice.get("finish_reason") if isinstance(choice.get("finish_reason"), str) else None
        meta = {"response_id": (response_id or "")[:120] or None, "served_model": (served or "")[:140] or None,
                "finish_reason": (finish or "")[:40] or None,
                "usage": {k: v for k, v in usage.items() if isinstance(v, int) and not isinstance(v, bool)}}
        return ChatResult(
            ref=ModelRef(self.instance_id, model_id), text=text,
            usage=ChatUsage(tokens_in if isinstance(tokens_in, int) else None,
                            tokens_out if isinstance(tokens_out, int) else None),
            served_model=meta["served_model"], finish_reason=meta["finish_reason"],
            response_id=meta["response_id"], provider_meta=meta,
        )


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
