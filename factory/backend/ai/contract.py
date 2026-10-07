"""The provider-neutral chat model contract (spec §45, §45B, DECISIONS FA-CHAT).

    Pipeline stage -> AIRole -> RoleRouter -> ModelRef -> ProviderRegistry
      -> ChatModelProvider -> ChatResult -> ai_calls

Phase 5 supports chat / text models only. The request reserves a ``tools``
slot so a later Copilot phase does not need a second provider stack, but no
provider accepts tools yet and nothing executes a tool call.

A ModelRef is opaque: the Factory never parses a model ID to learn who
serves it. The provider instance is named explicitly.
"""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal

# Safe characters only; no structure (vendor/model or otherwise) is assumed.
PROVIDER_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")
MODEL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,139}$")
# Role markers and framing a chat API adds around each message (counted as tokens).
MESSAGE_OVERHEAD_TOKENS = 16


@dataclass(frozen=True, order=True)
class ModelRef:
    """Which configured provider instance serves which of its models. Both parts are opaque IDs."""

    provider_id: str
    model_id: str

    def __post_init__(self) -> None:
        if not isinstance(self.provider_id, str) or not PROVIDER_ID_RE.fullmatch(self.provider_id):
            raise ValueError(f"not a provider instance ID: {self.provider_id!r}")
        if not isinstance(self.model_id, str) or not MODEL_ID_RE.fullmatch(self.model_id):
            raise ValueError(f"not a model ID: {self.model_id!r}")

    def public(self) -> dict[str, str]:
        return {"provider": self.provider_id, "model": self.model_id}


@dataclass(frozen=True)
class ChatMessage:
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class ToolSpec:
    """Reserved for a later phase (Copilot, spec §147A). Phase 5 providers refuse any tool."""

    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class ChatRequest:
    messages: tuple[ChatMessage, ...]
    max_output_tokens: int = 1024
    temperature: float = 0.0
    # The Factory-owned JSON schema the answer must match. Sent to providers
    # that support structured output as a hint; the Factory validates itself.
    response_schema: dict[str, Any] | None = None
    schema_id: str | None = None
    tools: tuple[ToolSpec, ...] = ()

    def input_chars(self) -> int:
        return sum(len(m.content) for m in self.messages)

    def input_bytes_bound(self) -> int:
        """UTF-8 bytes of everything sent as input, plus a per-message allowance.

        A byte-level tokenizer never needs more than one token per byte, so this
        bounds the input tokens whatever the script (CJK, emoji) of untrusted text.
        """
        size = sum(len(m.content.encode("utf-8")) + MESSAGE_OVERHEAD_TOKENS for m in self.messages)
        if self.response_schema is not None:
            size += len(json.dumps(self.response_schema, separators=(",", ":")).encode("utf-8"))
        return size


@dataclass(frozen=True)
class ChatUsage:
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(frozen=True)
class ChatResult:
    ref: ModelRef
    text: str
    usage: ChatUsage
    served_model: str | None = None          # what the provider says actually answered
    finish_reason: str | None = None
    response_id: str | None = None
    tool_calls: tuple[dict[str, Any], ...] = ()   # reserved; always empty in Phase 5
    # Small provider-native facts kept for provenance and debugging (IDs,
    # finish reason, raw usage numbers). Never the answer text, never a header.
    provider_meta: dict[str, Any] = field(default_factory=dict)


class CallOutcome(StrEnum):
    """How a submitted call ended (spec §91A)."""

    SUCCESS = "SUCCESS"
    DEFINITE_FAILURE = "DEFINITE_FAILURE"   # the provider certainly did not do (or bill) the work
    OUTCOME_UNKNOWN = "OUTCOME_UNKNOWN"     # the request may have been processed and billed


class FailureKind(StrEnum):
    """Why a call failed. Fits ai_calls.error_class (16 characters)."""

    NO_CREDENTIAL = "NO_CREDENTIAL"
    AUTH = "AUTH"
    REJECTED = "REJECTED"              # 4xx: the request itself was refused
    RATE_LIMITED = "RATE_LIMITED"
    UNAVAILABLE = "UNAVAILABLE"        # the provider said it cannot serve now
    NOT_CONNECTED = "NOT_CONNECTED"    # the connection was never made: nothing was sent
    TIMEOUT = "TIMEOUT"                # sent, no answer in time
    TRANSPORT = "TRANSPORT"            # sent, connection broke
    SERVER_ERROR = "SERVER_ERROR"      # 5xx other than "unavailable": it may have run
    BAD_RESPONSE = "BAD_RESPONSE"      # an answer arrived but is not a chat completion
    INVALID_OUTPUT = "INVALID_OUTPUT"  # an answer arrived but failed the Factory's schema
    UNSUPPORTED = "UNSUPPORTED"        # e.g. tools requested in Phase 5
    NOT_SENT = "NOT_SENT"              # reserved, then stopped before submission: provably not sent
    INTERRUPTED = "INTERRUPTED"        # the worker stopped while the request was out: it may have run


class ProviderCallError(Exception):
    """A provider call that did not succeed. ``message`` is safe to store and show: no secret, no body."""

    def __init__(self, outcome: CallOutcome, kind: FailureKind, message: str, *, http_status: int | None = None) -> None:
        if outcome is CallOutcome.SUCCESS:
            raise ValueError("a failure cannot have the SUCCESS outcome")
        super().__init__(message)
        self.outcome = outcome
        self.kind = kind
        self.message = message[:300]
        self.http_status = http_status

    @property
    def definite(self) -> bool:
        return self.outcome is CallOutcome.DEFINITE_FAILURE


class ChatModelProvider(ABC):
    """One configured provider instance (e.g. ``anymodel``, ``mock``).

    ``complete`` makes exactly ONE network submission (or none) and never
    retries on its own: the Factory owns retries and fallbacks (spec §91A).
    """

    instance_id: str
    label: str
    paid: bool

    @abstractmethod
    def complete(self, model_id: str, request: ChatRequest, *, structured_output: bool = False) -> ChatResult:
        """``structured_output``: the catalog says this model accepts a JSON schema natively."""

    def credential_ready(self) -> bool:
        """True when a call could be authenticated. Checked before any budget is reserved."""
        return True

    @staticmethod
    def refuse_tools(request: ChatRequest) -> None:
        if request.tools:
            raise ProviderCallError(CallOutcome.DEFINITE_FAILURE, FailureKind.UNSUPPORTED,
                                    "tool calling is reserved for a later phase")
