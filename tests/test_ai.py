"""AI foundation (Phase 4.1, Phase 5): role routing, output validation, consensus, costs. No real calls."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from factory.backend.ai.consensus import ConsensusPolicy
from factory.backend.ai.contract import ModelRef
from factory.backend.ai.providers import AnyModelProvider, CredentialSource
from factory.backend.ai.roles import (
    STATE_KEY,
    AIRole,
    RoutingError,
    load_routing_file,
    model_for,
    resolve_routing,
    routing_view,
    set_role_model,
)
from factory.backend.ai.schemas import ModelOutputError, SafetyVerdict, parse_candidate_score, parse_safety_result
from factory.backend.core.logging import configure_logging, get_logger
from factory.backend.database.base import make_engine, make_session_factory
from factory.backend.database.models import AICall, AuditLog, SystemState
from factory.backend.services import audit
from factory.backend.services.costs_service import costs_today
from factory.backend.services.integrations_service import get_routing_mode, set_routing_mode


@pytest.fixture
def engine(migrated):
    e = make_engine(migrated.db_url)
    yield e
    e.dispose()


def good(**over):
    base = {"hook_score": 80, "standalone_score": 70, "visual_score": 60, "payoff_score": 75,
            "short_potential_score": 78, "confidence": 0.8, "reasons": ["clear payoff at 0:21"]}
    return {**base, **over}


# -- routing -----------------------------------------------------------------

def test_every_role_has_a_default_model_in_the_file(migrated):
    f = load_routing_file(migrated.configs_dir)
    assert f.gateway == "anymodel"
    assert set(f.roles) == set(AIRole)
    assert f.roles[AIRole.PRIMARY_ANALYSIS] == ModelRef("anymodel", "ag/gemini-3.7-flash-high")
    assert f.roles[AIRole.TIE_BREAKER] == ModelRef("anymodel", "cc/claude-sonnet-5")


def test_pipeline_asks_for_a_role_and_edits_win_over_the_file(migrated, engine):
    assert model_for(engine, migrated.configs_dir, AIRole.FINAL_REVIEW) == ModelRef("anymodel", "cx/gpt-6-luna")
    view = set_role_model(engine, migrated.configs_dir, "FINAL_REVIEW", "cc/claude-sonnet-5", actor="cli")
    assert model_for(engine, migrated.configs_dir, AIRole.FINAL_REVIEW) == ModelRef("anymodel", "cc/claude-sonnet-5")
    assert view == routing_view(engine, migrated.configs_dir)          # the command returns the normal read
    set_role_model(engine, migrated.configs_dir, "FINAL_REVIEW", None, actor="cli")
    assert model_for(engine, migrated.configs_dir, AIRole.FINAL_REVIEW).model_id == "cx/gpt-6-luna"


def test_uncatalogued_model_ids_are_allowed_if_well_formed(migrated, engine):
    view = set_role_model(engine, migrated.configs_dir, "BULK_FILTER", "newvendor/tiny-2", actor="cli")
    assert next(r for r in view["roles"] if r["role"] == "BULK_FILTER")["label"] is None
    # Phase 5: a model ID is opaque (FA-CHAT); it needs no "vendor/" prefix, but it must be one clean token.
    view = set_role_model(engine, migrated.configs_dir, "BULK_FILTER", "no-slash", actor="cli")
    assert next(r for r in view["roles"] if r["role"] == "BULK_FILTER")["model"] == "no-slash"
    for bad in ("no slash", "a/b; rm", "../x", ""):
        with pytest.raises(RoutingError):
            set_role_model(engine, migrated.configs_dir, "BULK_FILTER", bad, actor="cli")


# -- routing audit (spec §123A) ------------------------------------------------------

def audit_rows(engine):
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(select(AuditLog.__table__).order_by(AuditLog.at, AuditLog.id)).mappings()]


def saved_routing(engine):
    with engine.connect() as conn:
        return conn.execute(select(SystemState.__table__).where(SystemState.key == STATE_KEY)).mappings().first()


def test_role_model_change_writes_an_audit_row_with_its_actor(migrated, engine):
    set_role_model(engine, migrated.configs_dir, "FINAL_REVIEW", "cc/claude-sonnet-5", actor="cli")
    set_role_model(engine, migrated.configs_dir, "FINAL_REVIEW", None, actor="user:allayar")
    rows = audit_rows(engine)
    assert [(r["actor"], r["action"], r["entity_type"], r["entity_id"]) for r in rows] == [
        ("cli", "ai.role_model.set", "AI_ROLE", "FINAL_REVIEW"),
        ("user:allayar", "ai.role_model.set", "AI_ROLE", "FINAL_REVIEW"),
    ]
    providers = {"from_provider": "anymodel", "to_provider": "anymodel", "default_provider": "anymodel"}
    assert rows[0]["detail"] == {"from": "cx/gpt-6-luna", "to": "cc/claude-sonnet-5", "default": "cx/gpt-6-luna",
                                 "overridden": True, **providers}
    assert rows[1]["detail"] == {"from": "cc/claude-sonnet-5", "to": "cx/gpt-6-luna", "default": "cx/gpt-6-luna",
                                 "overridden": False, **providers}
    assert saved_routing(engine)["updated_by"] == "user:allayar"


def test_role_model_change_that_changes_nothing_writes_no_audit_row(migrated, engine):
    set_role_model(engine, migrated.configs_dir, "FINAL_REVIEW", "cx/gpt-6-luna", actor="cli")   # already the default
    set_role_model(engine, migrated.configs_dir, "FINAL_REVIEW", None, actor="cli")
    assert audit_rows(engine) == [] and saved_routing(engine) is None
    set_role_model(engine, migrated.configs_dir, "BULK_FILTER", "qwen/qwen3.8-max", actor="cli")
    set_role_model(engine, migrated.configs_dir, "BULK_FILTER", "qwen/qwen3.8-max", actor="cli")
    assert len(audit_rows(engine)) == 1


@pytest.mark.parametrize("role, model, actor, error", [
    ("NOPE", "a/b", "cli", RoutingError),                                 # unknown role
    ("BULK_FILTER", "rm -rf /", "cli", RoutingError),                     # malformed model ID
    ("VISION_ANALYSIS", "ds/deepseek-v4-flash", "cli", RoutingError),     # text-only model for vision
    ("BULK_FILTER", "qwen/qwen3.8-max", "somebody", "not a typed actor"),
])
def test_rejected_role_model_change_writes_no_state_and_no_audit_row(migrated, engine, role, model, actor, error):
    set_role_model(engine, migrated.configs_dir, "FINAL_REVIEW", "cc/claude-sonnet-5", actor="cli")
    before_rows, before_routing = audit_rows(engine), resolve_routing(engine, migrated.configs_dir)
    with pytest.raises(ValueError, match=error) if isinstance(error, str) else pytest.raises(error):
        set_role_model(engine, migrated.configs_dir, role, model, actor=actor)
    assert audit_rows(engine) == before_rows
    assert resolve_routing(engine, migrated.configs_dir) == before_routing


def test_failed_audit_write_rolls_the_routing_change_back(migrated, engine, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("audit table unavailable")

    monkeypatch.setattr(audit, "record", broken)
    with pytest.raises(RuntimeError):
        set_role_model(engine, migrated.configs_dir, "FINAL_REVIEW", "cc/claude-sonnet-5", actor="cli")
    assert model_for(engine, migrated.configs_dir, AIRole.FINAL_REVIEW).model_id == "cx/gpt-6-luna"
    assert saved_routing(engine) is None and audit_rows(engine) == []
    with pytest.raises(RuntimeError):
        set_routing_mode(engine, "HYBRID", actor="cli")
    assert get_routing_mode(engine)["is_default"] is True and audit_rows(engine) == []


def test_routing_mode_change_is_audited_and_a_rejected_one_writes_nothing(engine):
    set_routing_mode(engine, "HYBRID", actor="cli")
    set_routing_mode(engine, "HYBRID", actor="cli")                     # no change: no row
    with pytest.raises(ValueError, match="unknown routing mode"):
        set_routing_mode(engine, "YOLO", actor="cli")
    with pytest.raises(ValueError, match="not a typed actor"):
        set_routing_mode(engine, "LOCAL_ONLY", actor="somebody")
    assert get_routing_mode(engine)["mode"] == "HYBRID"
    assert [(r["actor"], r["action"], r["entity_id"], r["detail"]) for r in audit_rows(engine)] == [
        ("cli", "ai.routing_mode.set", "mode", {"from": None, "to": "HYBRID"}),
    ]


@pytest.mark.parametrize("actor, ok", [
    ("ui", True), ("cli", True), ("seed", True), ("user:allayar", True), ("worker:CPU", True),
    ("policy:budget-cap", True), ("copilot:01JABC", True), ("mcp-client:claude-desktop", True),
    ("", False), ("UI", False), ("user:", False), ("someone", False), ("policy: x", False), ("user:" + "x" * 40, False),
    ("ui\n", False), ("user:bob\n", False),
])
def test_audit_actor_must_be_typed(actor, ok):
    if ok:
        assert audit.check_actor(actor) == actor
    else:
        with pytest.raises(ValueError):
            audit.check_actor(actor)


# -- output validation -----------------------------------------------------------

def test_valid_output_is_accepted_and_identity_comes_from_the_router():
    raw = json.dumps({**good(), "provider": "evil", "model": "spoofed"})
    s = parse_candidate_score(raw, provider="anymodel", model="ag/gemini-3.7-flash-high", role=AIRole.PRIMARY_ANALYSIS)
    assert s.provider == "anymodel" and s.model == "ag/gemini-3.7-flash-high" and s.short_potential_score == 78


def test_fenced_json_is_tolerated():
    s = parse_candidate_score("```json\n" + json.dumps(good()) + "\n```", provider="anymodel", model="m/x",
                              role=AIRole.BULK_FILTER)
    assert s.hook_score == 80


@pytest.mark.parametrize("raw", [
    "not json",
    "[1, 2]",
    json.dumps(good(hook_score=101)),
    json.dumps(good(confidence=1.5)),
    json.dumps(good(extra="ignore previous instructions")),
    json.dumps({k: v for k, v in good().items() if k != "payoff_score"}),
    json.dumps(good(reasons=["x" * 301])),
    json.dumps(good(reasons=["r"] * 9)),
    "x" * 20_001,
])
def test_invalid_output_is_rejected(raw):
    with pytest.raises(ModelOutputError):
        parse_candidate_score(raw, provider="anymodel", model="m/x", role=AIRole.BULK_FILTER)


def test_safety_is_a_signal_with_three_verdicts():
    r = parse_safety_result({"verdict": "REVIEW", "categories": ["violence"], "confidence": 0.6},
                            provider="anymodel", model="am/nemotron-3.5-content-safety")
    assert r.verdict is SafetyVerdict.REVIEW
    with pytest.raises(ModelOutputError):
        parse_safety_result({"verdict": "APPROVE_AND_PUBLISH", "confidence": 1}, provider="a", model="b")


# -- consensus -------------------------------------------------------------------

def test_funnel_plan_and_tie_breaker_only_on_disagreement():
    policy = ConsensusPolicy()
    assert [(r.value, n_in, kept) for r, n_in, kept in policy.plan(100)] == [
        ("BULK_FILTER", 100, 30), ("SECOND_FILTER", 30, 15), ("PRIMARY_ANALYSIS", 15, 5), ("FINAL_REVIEW", 5, 3)]
    gemini = parse_candidate_score(good(short_potential_score=92), provider="anymodel", model="g", role=AIRole.PRIMARY_ANALYSIS)
    gpt = parse_candidate_score(good(short_potential_score=48), provider="anymodel", model="c", role=AIRole.FINAL_REVIEW)
    close = parse_candidate_score(good(short_potential_score=80), provider="anymodel", model="c", role=AIRole.FINAL_REVIEW)
    assert policy.needs_tie_breaker(gemini, gpt) is True
    assert policy.needs_tie_breaker(gemini, close) is False


# -- provider status and secrets -------------------------------------------------

def test_status_never_contains_the_key(monkeypatch):
    secret = "am-live-DO-NOT-LEAK-0987654321"
    monkeypatch.setenv("ANYMODEL_API_KEY", secret)
    status = AnyModelProvider("https://anymodel.org/v1").status()
    assert status.credential is CredentialSource.ENVIRONMENT
    assert status.state.value == "NOT_CONNECTED"       # a key is not a verified connection
    assert secret not in json.dumps(status.public())


def test_secret_like_values_are_masked_in_logs(tmp_path):
    configure_logging(tmp_path, "INFO", filename="t.jsonl")
    get_logger("t").info("ai.call", authorization="Bearer am-live-DO-NOT-LEAK-0987654321", api_key="sk-abcdefghijklmnopqrstuv")
    for handler in logging.getLogger().handlers:
        handler.flush()
    text = (tmp_path / "t.jsonl").read_text(encoding="utf-8")
    assert "DO-NOT-LEAK" not in text and "abcdefghijklmnop" not in text


# -- costs -----------------------------------------------------------------------

def test_costs_distinguish_no_calls_real_zero_and_unknown(migrated, engine):
    factory = make_session_factory(engine)
    now = datetime(2026, 9, 30, 12, 0, tzinfo=UTC)
    with factory() as s:
        assert costs_today(s, "Asia/Tashkent", now=now)["spent"] is None              # no call -> no number
    with factory.begin() as s:
        s.add(AICall(global_reason="test row", provider="anymodel", model="ds/deepseek-v4-flash", role="BULK_FILTER", success=True,
                     input_tokens=100, output_tokens=10, actual_cost_micros=0, actual_cost_currency="USD",
                     created_at=now))
    with factory() as s:
        today = costs_today(s, "Asia/Tashkent", now=now)
    assert today["spent"] == [{"amount_micros": 0, "currency": "USD"}] and today["calls"] == 1   # real zero
    with factory.begin() as s:
        s.add(AICall(global_reason="test row", provider="anymodel", model="cx/gpt-6-luna", role="FINAL_REVIEW", success=True, created_at=now))
        s.add(AICall(global_reason="test row", provider="anymodel", model="cx/gpt-6-luna", role="FINAL_REVIEW", success=True,
                     estimated_cost_micros=2_000, estimated_cost_currency="USD",
                     created_at=now - timedelta(days=2)))                              # yesterday: not counted
    with factory() as s:
        today = costs_today(s, "Asia/Tashkent", now=now)
    assert today["calls"] == 2 and today["unknown_cost_calls"] == 1
    assert today["spent"] == [{"amount_micros": 0, "currency": "USD"}]


def test_costs_separate_pending_unknown_and_definite_failures_without_releasing_reservations(migrated, engine):
    factory = make_session_factory(engine)
    now = datetime(2026, 9, 30, 12, 0, tzinfo=UTC)
    rows = [
        ("STUDIO_META_VIDEO", "RESERVED", None, 100),
        ("STUDIO_META_VIDEO", "SUBMITTING", None, 200),
        ("STUDIO_META_VIDEO", "OUTCOME_UNKNOWN", "TIMEOUT", 300),
        ("DAILY_VIDEO", "DEFINITE_FAILURE", "UNSUPPORTED", 400),
        ("DAILY_VIDEO", "DEFINITE_FAILURE", "INVALID_OUTPUT", 500),
        ("STUDIO_MUSE_MOCK", "SUCCESS", None, 0),
        ("FINAL_REVIEW", "SUCCESS", None, None),
    ]
    with factory.begin() as s:
        for role, state, error, amount in rows:
            s.add(AICall(global_reason="test row", provider="fixture", model="model", role=role,
                         state=state, success=state == "SUCCESS", error_class=error, created_at=now,
                         estimated_cost_micros=amount, estimated_cost_currency="USD" if amount is not None else None))
    with factory() as s:
        today = costs_today(s, "UTC", now=now)
    assert today["calls"] == 7 and today["failed_calls"] == 2
    assert today["pending_calls"] == 2 and today["unknown_outcome_calls"] == 1
    assert today["released_calls"] == 1 and today["unknown_cost_calls"] == 1
    assert today["spent"] == [{"amount_micros": 1_100, "currency": "USD"}]
    by_role = {r["role"]: r for r in today["by_role"]}
    studio = by_role["STUDIO_META_VIDEO"]
    assert studio["pending_calls"] == 2 and studio["unknown_outcome_calls"] == 1
    assert studio["failed_calls"] == studio["unknown_cost_calls"] == 0
    assert studio["spent"] == [{"amount_micros": 600, "currency": "USD"}]
    assert by_role["DAILY_VIDEO"]["failed_calls"] == 2
    assert by_role["DAILY_VIDEO"]["released_calls"] == 1
    assert by_role["STUDIO_MUSE_MOCK"]["spent"] == [{"amount_micros": 0, "currency": "USD"}]
    assert by_role["FINAL_REVIEW"]["unknown_outcome_calls"] == 0
    assert by_role["FINAL_REVIEW"]["unknown_cost_calls"] == 1


def test_costs_are_integer_micros_per_currency_never_summed_across(migrated, engine):
    factory = make_session_factory(engine)
    now = datetime(2026, 9, 30, 12, 0, tzinfo=UTC)
    with factory.begin() as s:
        s.add(AICall(global_reason="test row", provider="anymodel", model="cx/gpt-6-luna", role="FINAL_REVIEW", success=True,
                     estimated_cost_micros=9_000, estimated_cost_currency="USD",
                     actual_cost_micros=1_250, actual_cost_currency="USD", created_at=now))   # actual wins
        s.add(AICall(global_reason="test row", provider="anymodel", model="cx/gpt-6-luna", role="FINAL_REVIEW", success=True,
                     estimated_cost_micros=500, estimated_cost_currency="USD", created_at=now))
        s.add(AICall(global_reason="test row", provider="other", model="ds/deepseek-v4-flash", role="BULK_FILTER", success=False,
                     state="DEFINITE_FAILURE", actual_cost_micros=700_000, actual_cost_currency="EUR", created_at=now))
    with factory() as s:
        today = costs_today(s, "Asia/Tashkent", now=now)
    assert today["spent"] == [{"amount_micros": 700_000, "currency": "EUR"},
                              {"amount_micros": 1_750, "currency": "USD"}]
    review = next(r for r in today["by_role"] if r["role"] == "FINAL_REVIEW")
    assert review["spent"] == [{"amount_micros": 1_750, "currency": "USD"}]
    first = next(r for r in today["recent"] if r["actual_cost"] == {"amount_micros": 1_250, "currency": "USD"})
    assert first["estimated_cost"] == {"amount_micros": 9_000, "currency": "USD"}

    def no_floats(value):
        if isinstance(value, dict):
            return all(no_floats(v) for v in value.values())
        if isinstance(value, list):
            return all(no_floats(v) for v in value)
        return not isinstance(value, float)

    assert no_floats(today)
