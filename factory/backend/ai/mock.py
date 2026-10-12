"""MockAIProvider: deterministic, offline, no key, no cost (AN-7, FA-PROMPT, spec §156).

The default provider for tests and CI. The same request always gets the same
answer. It knows how to answer the Factory's own schemas through small
"responders" keyed by schema id, so ranking, budget, routing and Discovery
tests run end to end without a paid model.

For failure tests a script can make the next calls fail in a chosen way
(DEFINITE_FAILURE, OUTCOME_UNKNOWN, invalid JSON) without any network.
"""

from __future__ import annotations

import hashlib
import json
from collections import deque
from collections.abc import Callable, Iterable
from typing import Any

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

Responder = Callable[[ChatRequest], dict[str, Any]]
RESPONDERS: dict[str, Responder] = {}

# Script steps: "ok", "invalid_json", "wrong_shape", "definite", "rate_limited", "unknown".
SCRIPT_STEPS = frozenset({"ok", "invalid_json", "wrong_shape", "definite", "rate_limited", "unknown"})


def responder(schema_id: str) -> Callable[[Responder], Responder]:
    def register(fn: Responder) -> Responder:
        RESPONDERS[schema_id] = fn
        return fn

    return register


def stable_int(*parts: str, modulo: int = 101) -> int:
    digest = hashlib.sha256("\x1f".join(parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % modulo


class MockAIProvider(ChatModelProvider):
    def __init__(self, instance_id: str = "mock", *, label: str = "Mock", paid: bool = False,
                 script: Iterable[str] = ()) -> None:
        self.instance_id = instance_id
        self.label = label
        self.paid = paid
        self.script: deque[str] = deque(script)
        unknown = set(self.script) - SCRIPT_STEPS
        if unknown:
            raise ValueError(f"unknown mock steps: {sorted(unknown)}")
        self.calls: list[tuple[str, ChatRequest]] = []

    def complete(self, model_id: str, request: ChatRequest, *, structured_output: bool = False) -> ChatResult:
        self.refuse_tools(request)
        self.calls.append((model_id, request))
        step = self.script.popleft() if self.script else "ok"
        if step == "definite":
            raise ProviderCallError(CallOutcome.DEFINITE_FAILURE, FailureKind.UNAVAILABLE, "mock: unavailable",
                                    http_status=503)
        if step == "rate_limited":
            raise ProviderCallError(CallOutcome.DEFINITE_FAILURE, FailureKind.RATE_LIMITED, "mock: rate limited",
                                    http_status=429)
        if step == "unknown":
            raise ProviderCallError(CallOutcome.OUTCOME_UNKNOWN, FailureKind.TIMEOUT, "mock: no answer in time")
        if step == "invalid_json":
            text = "Sure! Here are the scores you asked for."
        elif step == "wrong_shape":
            text = json.dumps({"items": "not a list"})
        else:
            answer = RESPONDERS.get(request.schema_id or "", _echo)(request)
            text = json.dumps(answer, sort_keys=True)
        ref = ModelRef(self.instance_id, model_id)
        usage = ChatUsage(input_tokens=max(1, request.input_chars() // 4), output_tokens=max(1, len(text) // 4))
        response_id = f"mock-{stable_int(model_id, text, modulo=10**12)}"
        return ChatResult(ref=ref, text=text, usage=usage, served_model=model_id, finish_reason="stop",
                          response_id=response_id,
                          provider_meta={"response_id": response_id, "finish_reason": "stop",
                                         "served_model": model_id})


def _echo(request: ChatRequest) -> dict[str, Any]:
    return {"ok": True, "messages": len(request.messages)}


@responder("discovery.rank_metadata.v1")
def _rank_metadata(request: ChatRequest) -> dict[str, Any]:
    """Deterministic scores from the request data: keyword overlap for relevance, duration for potential."""
    user = request.messages[-1].content
    profile = _json_after(user, "ACCOUNT PROFILE (data):")
    candidates = _json_after(user, "CANDIDATES (data):")
    terms = {w for q in profile.get("queries", []) for w in str(q).lower().split() if len(w) >= 3}
    items = []
    for c in candidates:
        text = f"{c.get('title', '')} {' '.join(c.get('tags', []))}".lower()
        hits = sorted(t for t in terms if t in text)
        relevance = min(100, 30 + 25 * len(hits)) if terms else 50
        seconds = c.get("duration_seconds") or 0
        potential = 75 if 240 <= seconds <= 3 * 3600 else 40 if seconds > 60 else 15
        reasons = [f"mock: matched {', '.join(hits)}" if hits else "mock: no profile term in the title or tags"]
        items.append({"ref": c["ref"], "niche_relevance": relevance, "short_potential": potential, "reasons": reasons})
    return {"items": items}


def _json_after(text: str, marker: str) -> Any:
    start = text.index(marker) + len(marker)
    decoder = json.JSONDecoder()
    value, _end = decoder.raw_decode(text[start:].lstrip())
    return value
