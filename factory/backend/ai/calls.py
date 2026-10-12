"""Running one AI role call: route -> reserve -> submit once -> record -> validate (spec §45A, §91A, §126).

    Pipeline stage -> AIRole -> RoleRouter -> ModelRef -> ProviderRegistry
      -> ChatModelProvider -> ChatResult -> ai_calls -> Factory validation

Rules enforced here:

* Every call belongs to exactly one owning run (FA-RUNOWNER): a DiscoveryRun
  in Phase 5, or an explicit GLOBAL case with a reason.
* A paid call needs paid AI switched on and a successful budget reservation;
  the reservation is the ai_calls row, written before anything is sent.
* One submission per row. No transaction is open while the provider works.
* Nothing is reserved or sent unless the caller still owns the run (P5-FENCE):
  the run is RUNNING and its job is held with the caller's lease token. Both
  the reservation and the claim before sending check this in their own
  transaction (OwnerStopped), so a cancelled run, a reclaimed lease or a
  worker superseded by a newer attempt sends nothing. Recording the answer of
  a request that was already sent (``_finish``, ``_mark_invalid``) is not
  fenced: the money was spent, so the outcome must be written.
* The claim is also once per subject: a subject that another request of the
  same run already submitted (or got an unusable answer for) is never
  claimed again (CallSuperseded). A fallback inside one ``run()`` shares its
  request ID and is not affected.
* A row that a stopped worker left behind is settled by ``settle_interrupted``:
  RESERVED was provably never sent (released), SUBMITTING becomes
  OUTCOME_UNKNOWN. Callers use ``subject_key`` to see that something was
  already sent for the same subject and never send it again.
* Fallback to the next ModelRef only after a DEFINITE failure (including an
  answer that fails the Factory's schema). After OUTCOME_UNKNOWN nothing is
  retried and nothing falls back: the request may have run and billed.
* The answer is validated against the Factory-owned schema by ``parse``;
  what the provider claims about JSON or schema compliance does not count.
  Any exception from ``parse`` rejects the answer (INVALID_OUTPUT).
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Generic, TypeVar

from sqlalchemy import Connection, Engine, exists, insert, select, update
from sqlalchemy.sql.elements import ColumnElement

from factory.backend.ai import budget
from factory.backend.ai.contract import (
    CallOutcome,
    ChatModelProvider,
    ChatRequest,
    ChatResult,
    FailureKind,
    ModelRef,
    ProviderCallError,
)
from factory.backend.ai.prompts import RenderedPrompt
from factory.backend.ai.registry import ProviderRegistry, UnknownProvider
from factory.backend.ai.roles import AIRole, CatalogEntry, Route, RoutingFile, load_routing_file, route_for
from factory.backend.ai.schemas import ModelOutputError
from factory.backend.core.ids import canonical_json, new_ulid, sha256_hex, utcnow
from factory.backend.core.logging import get_logger
from factory.backend.core.money import Money
from factory.backend.database.base import write_transaction
from factory.backend.database.models import AICall
from factory.backend.jobs import fence
from factory.backend.settings import Settings

log = get_logger(__name__)
T = TypeVar("T")
_calls = AICall.__table__

# States of a call that may still be in flight or may have run.
OPEN_STATES = ("RESERVED", "SUBMITTING")
MAY_HAVE_RUN = ("SUBMITTING", "SUCCESS", "OUTCOME_UNKNOWN")


@dataclass(frozen=True)
class CallOwner:
    """The one run an AI call belongs to (FA-RUNOWNER)."""

    discovery_run_id: str | None = None
    account_id: str | None = None
    job_id: str | None = None
    global_reason: str | None = None
    # The owning worker's lease token (memory only, never stored): the fence of a run-owned call.
    lease_token: str | None = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.discovery_run_id is not None:
            if not self.account_id or self.global_reason is not None:
                raise ValueError("a run-owned call needs the account and no GLOBAL reason")
            if not self.lease_token:
                raise ValueError("a run-owned call needs its worker's lease token")
        elif not (self.global_reason or "").strip():
            raise ValueError("a call without an owning run must state its GLOBAL reason")

    @property
    def scope(self) -> str:
        return "DISCOVERY_RUN" if self.discovery_run_id else "GLOBAL"


@dataclass(frozen=True)
class Attempt:
    ref: ModelRef
    outcome: str                  # SUCCESS / DEFINITE_FAILURE / OUTCOME_UNKNOWN / SKIPPED
    kind: str | None = None
    call_id: str | None = None


@dataclass(frozen=True)
class ValidatedCall(Generic[T]):
    value: T
    call_id: str
    ref: ModelRef
    served_model: str | None
    attempts: tuple[Attempt, ...]


class AIUnavailable(Exception):
    """Every ModelRef of the route failed definitely (or could not be tried). Nothing is pending."""

    def __init__(self, message: str, attempts: tuple[Attempt, ...]) -> None:
        super().__init__(message)
        self.attempts = attempts


class CallSuperseded(Exception):
    """This worker's reservation was settled, or its subject was already submitted by another request: send nothing."""


class OwnerStopped(CallSuperseded):
    """The caller no longer owns the run (cancelled, failed or finished, or its lease was reclaimed): send nothing."""


class AIOutcomeUnknown(Exception):
    """A submitted call has no known outcome. It is not retried and does not fall back (spec §91A)."""

    def __init__(self, call_id: str, attempts: tuple[Attempt, ...]) -> None:
        super().__init__(f"AI call {call_id} has an unknown outcome; it is not retried")
        self.call_id = call_id
        self.attempts = attempts


def estimate_cost(entry: CatalogEntry | None, request: ChatRequest) -> Money | None:
    """Upper bound for the reservation, from the catalog price only. None = no price configured.

    Input tokens are bounded by UTF-8 bytes (one token per byte at most) plus
    per-message framing and the response schema, so untrusted text in any
    script cannot make a call cost more than it reserved.
    """
    if entry is None or entry.price is None:
        return None
    tokens_in = request.input_bytes_bound()
    tokens_out = request.max_output_tokens
    p = entry.price
    micros = math.ceil(tokens_in * p.input_micros_per_mtok / 1_000_000) \
        + math.ceil(tokens_out * p.output_micros_per_mtok / 1_000_000)
    return Money(micros, p.currency)


def actual_cost(entry: CatalogEntry | None, result: ChatResult) -> Money | None:
    """From reported usage and the configured price; unknown stays unknown (spec §125)."""
    if entry is None or entry.price is None:
        return None
    tokens_in, tokens_out = result.usage.input_tokens, result.usage.output_tokens
    if tokens_in is None or tokens_out is None:
        return None
    p = entry.price
    micros = math.ceil(tokens_in * p.input_micros_per_mtok / 1_000_000) \
        + math.ceil(tokens_out * p.output_micros_per_mtok / 1_000_000)
    return Money(micros, p.currency)


def request_fingerprint(ref: ModelRef, request: ChatRequest) -> str:
    """sha256 of what is sent, for provenance without storing third-party text (spec §29A)."""
    return sha256_hex(canonical_json({
        "provider": ref.provider_id, "model": ref.model_id, "max_output_tokens": request.max_output_tokens,
        "temperature": request.temperature, "schema_id": request.schema_id,
        "messages": [[m.role, m.content] for m in request.messages],
    }))


def _may_have_run(t: Any) -> ColumnElement[bool]:
    """A row (of table or alias ``t``) whose request was submitted or whose answer was unusable: it may have billed."""
    return t.c.state.in_(MAY_HAVE_RUN) | t.c.error_class.in_((FailureKind.INVALID_OUTPUT.value,
                                                              FailureKind.BAD_RESPONSE.value))


def _not_sent_before(t: Any) -> ColumnElement[bool]:
    """Claim-once: no other request of the run already submitted this row's subject (the ``subjects_sent`` rule)."""
    other = _calls.alias("sent_before")
    return t.c.subject_key.is_(None) | ~exists().where(
        other.c.discovery_run_id == t.c.discovery_run_id, other.c.subject_key == t.c.subject_key,
        other.c.request_id != t.c.request_id, _may_have_run(other))


@dataclass
class ChatRunner:
    engine: Engine
    settings: Settings
    time_zone: str = "Asia/Tashkent"
    registry: ProviderRegistry | None = None
    routing: RoutingFile | None = None
    clock: Callable[[], datetime] = field(default=utcnow)

    def __post_init__(self) -> None:
        self.routing = self.routing or load_routing_file(self.settings.configs_dir)
        self.registry = self.registry or ProviderRegistry.from_config(self.settings, self.routing)

    def route(self, role: AIRole) -> Route:
        return route_for(self.engine, self.settings.configs_dir, role)

    def run(self, role: AIRole, prompt: RenderedPrompt, parse: Callable[[str], T], *, owner: CallOwner,
            schema: dict[str, Any] | None = None, max_output_tokens: int = 1024,
            route: Route | None = None, subject_key: str | None = None) -> ValidatedCall[T]:
        route = route or self.route(role)
        request = ChatRequest(messages=prompt.messages, max_output_tokens=max_output_tokens, response_schema=schema,
                              schema_id=prompt.template.schema)
        request_id = new_ulid()
        attempts: list[Attempt] = []
        for position, ref in enumerate(route.refs()):
            try:
                provider = self.registry.get(ref.provider_id)   # type: ignore[union-attr]
            except UnknownProvider:
                attempts.append(Attempt(ref, "SKIPPED", "NO_PROVIDER"))
                continue
            if not provider.credential_ready():
                attempts.append(Attempt(ref, "SKIPPED", FailureKind.NO_CREDENTIAL.value))
                continue
            entry = self.routing.entry(ref)                     # type: ignore[union-attr]
            call_id = self._reserve(role, ref, provider, entry, request, prompt, owner, request_id, position,
                                    subject_key)
            try:
                result = self._submit(call_id, provider, ref, entry, request, owner)
            except ProviderCallError as exc:
                attempts.append(Attempt(ref, exc.outcome.value, exc.kind.value, call_id))
                if not exc.definite:
                    raise AIOutcomeUnknown(call_id, tuple(attempts)) from None
                continue                                         # definite: the next ModelRef may try
            try:
                value = parse(result.text)
            except Exception as exc:  # noqa: BLE001 - whatever the check raises, the answer is not accepted
                self._mark_invalid(call_id, str(exc) if isinstance(exc, ModelOutputError)
                                   else f"output check failed ({type(exc).__name__})")
                attempts.append(Attempt(ref, CallOutcome.DEFINITE_FAILURE.value, FailureKind.INVALID_OUTPUT.value,
                                        call_id))
                continue
            attempts.append(Attempt(ref, CallOutcome.SUCCESS.value, None, call_id))
            return ValidatedCall(value, call_id, ref, result.served_model, tuple(attempts))
        raise AIUnavailable(f"no model could answer {role.value}", tuple(attempts))

    # -- the three short transactions around one submission ---------------------------

    def _reserve(self, role: AIRole, ref: ModelRef, provider: ChatModelProvider, entry: CatalogEntry | None,
                 request: ChatRequest, prompt: RenderedPrompt, owner: CallOwner, request_id: str,
                 position: int, subject_key: str | None) -> str:
        estimate = estimate_cost(entry, request)
        now = self.clock()
        call_id = new_ulid()
        with write_transaction(self.engine) as conn:
            if owner.discovery_run_id is not None and not fence.is_owner(
                    conn, owner.discovery_run_id, owner.lease_token or ""):
                raise OwnerStopped(owner.discovery_run_id)
            if provider.paid:
                policy = budget.get_policy(conn, self.time_zone)
                if not policy.enabled:
                    raise budget.BudgetError("PAID_AI_DISABLED", "Paid AI is switched off (the committed default).")
                if estimate is None:
                    raise budget.BudgetError("PRICE_UNKNOWN",
                                             f"{ref.model_id} has no configured price, so no budget can be reserved.")
                budget.check_reservation(conn, policy, estimate, now)
            conn.execute(insert(_calls).values(
                id=call_id, provider=ref.provider_id, model=ref.model_id, role=role.value,
                owner_scope=owner.scope, discovery_run_id=owner.discovery_run_id, account_id=owner.account_id,
                job_id=owner.job_id, global_reason=owner.global_reason, request_id=request_id,
                subject_key=subject_key, route_position=position, state="RESERVED", success=False,
                estimated_cost_micros=None if estimate is None else estimate.amount_micros,
                estimated_cost_currency=None if estimate is None else estimate.currency,
                prompt_id=prompt.template.id, prompt_version=prompt.template.version, prompt_sha256=prompt.sha256,
                schema_id=request.schema_id, request_sha256=request_fingerprint(ref, request), created_at=now,
            ))
        return call_id

    def _submit(self, call_id: str, provider: ChatModelProvider, ref: ModelRef, entry: CatalogEntry | None,
                request: ChatRequest, owner: CallOwner) -> ChatResult:
        """Claim RESERVED -> SUBMITTING in one transaction, then send. Nothing is sent unless the claim succeeds.

        The claim needs the run fence (a global call has no run) and, for a call with a subject, that no
        other request of the run already submitted that subject.
        """
        conditions = [_calls.c.id == call_id, _calls.c.state == "RESERVED", _not_sent_before(_calls)]
        if owner.discovery_run_id is not None:
            conditions.append(fence.run_owned(_calls.c.discovery_run_id, owner.lease_token or ""))
        owner_lost = False
        try:
            with write_transaction(self.engine) as conn:
                claimed = conn.execute(update(_calls).where(*conditions)
                                       .values(state="SUBMITTING", submitted_at=self.clock())).rowcount
                if not claimed and owner.discovery_run_id is not None:
                    owner_lost = not fence.is_owner(conn, owner.discovery_run_id, owner.lease_token or "")
        except Exception:
            self._release_unsent(call_id)          # nothing was sent: give the reservation back
            raise
        if not claimed:                            # no longer ours, settled meanwhile or already sent: never send
            self._release_unsent(call_id)
            if owner_lost:
                raise OwnerStopped(owner.discovery_run_id)
            raise CallSuperseded(call_id)
        started = time.monotonic()
        try:
            result = provider.complete(ref.model_id, request, structured_output=bool(entry and entry.structured_output))
        except ProviderCallError as exc:
            self._finish(call_id, exc.outcome.value, started, error_class=exc.kind.value, error_message=exc.message)
            raise
        except Exception as exc:  # noqa: BLE001 - a bug in an adapter after submitting: outcome unknown
            self._finish(call_id, CallOutcome.OUTCOME_UNKNOWN.value, started, error_class=FailureKind.TRANSPORT.value,
                         error_message=f"adapter error ({type(exc).__name__})")
            raise ProviderCallError(CallOutcome.OUTCOME_UNKNOWN, FailureKind.TRANSPORT,
                                    f"adapter error ({type(exc).__name__})") from None
        cost = actual_cost(entry, result)
        self._finish(call_id, CallOutcome.SUCCESS.value, started, result=result, cost=cost)
        return result

    # _finish, _release_unsent and _mark_invalid are deliberately NOT fenced: they record what happened to a
    # request that was already sent (or release one that was never sent), and that must be written whoever
    # owns the run now. The run's own writes are fenced in discovery/runs.py.

    def _finish(self, call_id: str, state: str, started: float, *, result: ChatResult | None = None,
                cost: Money | None = None, error_class: str | None = None, error_message: str | None = None) -> None:
        values: dict[str, Any] = {
            "state": state, "success": state == CallOutcome.SUCCESS.value, "finished_at": self.clock(),
            "latency_ms": int((time.monotonic() - started) * 1000), "error_class": error_class,
            "error_message": error_message,
        }
        if result is not None:
            values.update(
                served_model=result.served_model, input_tokens=result.usage.input_tokens,
                output_tokens=result.usage.output_tokens, provider_meta=result.provider_meta,
                output_sha256=sha256_hex(result.text),
                actual_cost_micros=None if cost is None else cost.amount_micros,
                actual_cost_currency=None if cost is None else cost.currency,
            )
        with write_transaction(self.engine) as conn:
            conn.execute(update(_calls).where(_calls.c.id == call_id).values(**values))
        log.info("ai.call.finished", call=call_id, state=state, error_class=error_class)

    def _release_unsent(self, call_id: str) -> None:
        try:
            with write_transaction(self.engine) as conn:
                conn.execute(update(_calls).where(_calls.c.id == call_id, _calls.c.state == "RESERVED").values(
                    state=CallOutcome.DEFINITE_FAILURE.value, success=False, error_class=FailureKind.NOT_SENT.value,
                    error_message="stopped before submission", finished_at=self.clock()))
        except Exception:  # noqa: BLE001 - best effort; settle_interrupted releases it later
            log.warning("ai.call.release_failed", call=call_id)

    def _mark_invalid(self, call_id: str, message: str) -> None:
        """The provider answered (and may have billed) but the answer failed the Factory's schema."""
        with write_transaction(self.engine) as conn:
            conn.execute(update(_calls).where(_calls.c.id == call_id).values(
                state=CallOutcome.DEFINITE_FAILURE.value, success=False,
                error_class=FailureKind.INVALID_OUTPUT.value, error_message=message[:300]))


# -- calls a stopped worker left behind (spec §91A) ----------------------------------------------


def settle_interrupted(conn: Connection, *, discovery_run_id: str, now: datetime) -> int:
    """Settle this run's calls that no live attempt owns any more. Call it before the run sends again.

    RESERVED rows were never submitted (SUBMITTING is always written first), so
    they are released. SUBMITTING rows may have run and billed: they become
    OUTCOME_UNKNOWN and keep holding their estimate. Nothing is resent.
    """
    owned = _calls.c.discovery_run_id == discovery_run_id
    released = conn.execute(update(_calls).where(owned, _calls.c.state == "RESERVED").values(
        state=CallOutcome.DEFINITE_FAILURE.value, success=False, error_class=FailureKind.NOT_SENT.value,
        error_message="stopped before submission", finished_at=now)).rowcount
    unknown = conn.execute(update(_calls).where(owned, _calls.c.state == "SUBMITTING").values(
        state=CallOutcome.OUTCOME_UNKNOWN.value, success=False, error_class=FailureKind.INTERRUPTED.value,
        error_message="the worker stopped while the request was out", finished_at=now)).rowcount
    if released or unknown:
        log.info("ai.calls.settled_interrupted", run=discovery_run_id, released=released, unknown=unknown)
    return int(released) + int(unknown)


def subjects_sent(conn: Connection, *, discovery_run_id: str) -> set[str]:
    """Subjects of this run that were already submitted and may have run (and billed): never send again."""
    rows = conn.execute(select(_calls.c.subject_key).where(
        _calls.c.discovery_run_id == discovery_run_id, _calls.c.subject_key.isnot(None), _may_have_run(_calls))).all()
    return {r.subject_key for r in rows}
