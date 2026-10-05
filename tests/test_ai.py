"""AI foundation (Phase 4.1): role routing, output validation, consensus, costs. No real calls."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta

import pytest

from factory.backend.ai.consensus import ConsensusPolicy
from factory.backend.ai.providers import AnyModelProvider, CredentialSource
from factory.backend.ai.roles import AIRole, RoutingError, load_routing_file, model_for, set_role_model
from factory.backend.ai.schemas import ModelOutputError, SafetyVerdict, parse_candidate_score, parse_safety_result
from factory.backend.core.logging import configure_logging, get_logger
from factory.backend.database.base import make_engine, make_session_factory
from factory.backend.database.models import AICall
from factory.backend.services.costs_service import costs_today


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
    assert f.roles[AIRole.PRIMARY_ANALYSIS] == "ag/gemini-3.7-flash-high"
    assert f.roles[AIRole.TIE_BREAKER] == "cc/claude-sonnet-5"


def test_pipeline_asks_for_a_role_and_edits_win_over_the_file(migrated, engine):
    assert model_for(engine, migrated.configs_dir, AIRole.FINAL_REVIEW) == ("anymodel", "cx/gpt-6-luna")
    set_role_model(engine, migrated.configs_dir, "FINAL_REVIEW", "cc/claude-sonnet-5")
    assert model_for(engine, migrated.configs_dir, AIRole.FINAL_REVIEW) == ("anymodel", "cc/claude-sonnet-5")
    set_role_model(engine, migrated.configs_dir, "FINAL_REVIEW", None)
    assert model_for(engine, migrated.configs_dir, AIRole.FINAL_REVIEW)[1] == "cx/gpt-6-luna"


def test_uncatalogued_model_ids_are_allowed_if_well_formed(migrated, engine):
    view = set_role_model(engine, migrated.configs_dir, "BULK_FILTER", "newvendor/tiny-2")
    assert next(r for r in view["roles"] if r["role"] == "BULK_FILTER")["label"] is None
    with pytest.raises(RoutingError):
        set_role_model(engine, migrated.configs_dir, "BULK_FILTER", "no-slash")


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
        assert costs_today(s, "Asia/Tashkent", now=now)["spent_usd"] is None          # no call -> no number
    with factory.begin() as s:
        s.add(AICall(provider="anymodel", model="ds/deepseek-v4-flash", role="BULK_FILTER", success=True,
                     input_tokens=100, output_tokens=10, actual_cost_usd=0.0, created_at=now))
    with factory() as s:
        today = costs_today(s, "Asia/Tashkent", now=now)
    assert today["spent_usd"] == 0.0 and today["calls"] == 1                          # real zero
    with factory.begin() as s:
        s.add(AICall(provider="anymodel", model="cx/gpt-6-luna", role="FINAL_REVIEW", success=True, created_at=now))
        s.add(AICall(provider="anymodel", model="cx/gpt-6-luna", role="FINAL_REVIEW", success=True,
                     estimated_cost_usd=0.002, created_at=now - timedelta(days=2)))    # yesterday: not counted
    with factory() as s:
        today = costs_today(s, "Asia/Tashkent", now=now)
    assert today["calls"] == 2 and today["unknown_cost_calls"] == 1 and today["spent_usd"] == 0.0
