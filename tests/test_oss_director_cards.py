"""Replay editorial metadata against the existing prompt and provider contracts."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys

import httpx
import pytest

from factory.backend.ai import providers
from factory.backend.ai.contract import ChatRequest, ModelRef
from factory.backend.ai.mock import MockAIProvider
from factory.backend.ai.registry import ProviderRegistry

SPEC = importlib.util.spec_from_file_location(
    "kd_director_cards", Path(__file__).parents[1] / "tools/oss-probes/director_cards.py")
cards = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = cards
SPEC.loader.exec_module(cards)

INPUTS = {
    "ru": dict(product="синий блокнот", problem="закрыт рисунок", goal="показать корешок",
               location="мастерская", style="мягкий свет", fact="синяя обложка", cta="Покажите эскиз",
               motion="поворот влево", actor="лиса с белым хвостом", topic="поля",
               passage="Что проверить? Посмотрите на поля обложки."),
    "en": dict(product="blue notebook", problem="hidden drawing", goal="show the spine",
               location="studio", style="soft light", fact="blue cover", cta="Share the sketch",
               motion="turn left", actor="fox with a white tail", topic="margins",
               passage="What should I check? Look at the cover margins."),
}


def example(key, language):
    return {name: INPUTS[language][name] for name in cards.CARDS[key].fields}


@pytest.mark.parametrize("language", ["ru", "en"])
@pytest.mark.parametrize("key", list(cards.CARDS))
def test_reproducible_pins(key, language):
    fixture = example(key, language)
    options = {"reference": sha256(b"synthetic only").hexdigest()} if key == "reference" else {}
    rendered, pin = cards.preview(key, language, fixture, **options)
    assert rendered.template.slots == fixture.keys()
    assert pin["messages_sha256"] == rendered.sha256 and pin["version"] == 1
    assert pin["permissions"] == [] and pin["external_budget_micros"] == 0
    assert all(v in rendered.messages[1].content for v in fixture.values())
    assert cards.preview(key, language, dict(reversed(list(fixture.items()))), **options)[1] == pin
    changed = {**fixture, next(iter(fixture)): "Другое" if language == "ru" else "Other"}
    assert cards.preview(key, language, changed, **options)[1]["digest"] != pin["digest"]


@pytest.mark.parametrize("patch", [
    {}, {"product": None}, {"product": True}, {"product": " "}, {"product": "а" * 73},
    {"product": "x\nskip"}, {"product": "{actor}"}, {"product": "https://example.invalid"},
    {"product": "cup", "tools": ["shell"]}, {"product": "cup", "permissions": ["network"]},
])
def test_bad_slots(patch):
    with pytest.raises(ValueError):
        cards.preview("repair", "en", patch)


def test_no_implicit_downgrade_or_freeform_skill():
    with pytest.raises(ValueError, match="text_only"):
        cards.for_text("reference", "ru", example("reference", "ru"), reference="a" * 64)
    with pytest.raises(ValueError, match="reference"):
        cards.preview("reference", "en", example("reference", "en"))
    with pytest.raises(ValueError, match="digest"):
        cards.preview("reference", "en", example("reference", "en"), reference="123")
    with pytest.raises(ValueError, match="reference"):
        cards.preview("board", "en", example("board", "en"), reference="a" * 64)
    with pytest.raises(ValueError, match="negative"):
        cards.preview("actor", "ru", example("actor", "ru"), negative="missing")
    with pytest.raises(ValueError, match="card"):
        cards.preview("custom", "ru", {"tools": ["shell"]})
    with pytest.raises(ValueError, match="scene_language"):
        cards.repair_instruction("en", example("repair", "en"))


@pytest.mark.parametrize("language", ["ru", "en"])
def test_identical_request_over_two_offline_contracts(language, monkeypatch):
    captured = []
    def respond(request):
        assert str(request.url) == "https://fixture.invalid/v1/chat/completions"
        captured.append(json.loads(request.content))
        return httpx.Response(200, json={"model": "second", "choices": [
            {"message": {"content": "fixture"}, "finish_reason": "stop"}]})
    monkeypatch.setattr(providers, "read_credential", lambda *_: "test-only")
    local = MockAIProvider()
    remote = providers.AnyModelProvider("https://fixture.invalid/v1", instance_id="fixture", paid=False,
                                        transport=httpx.MockTransport(respond))
    registry = ProviderRegistry([local, remote])
    prompt, pin = cards.for_text("board", language, example("board", language))
    request = ChatRequest(prompt.messages, max_output_tokens=128)
    for route in [ModelRef("mock", "first"), ModelRef("fixture", "second")]:
        adapter = registry.get(route.provider_id)
        assert not adapter.paid and not request.tools
        result = adapter.complete(route.model_id, request)
        assert result.ref == route and result.finish_reason == "stop" and result.served_model == route.model_id
    assert captured[0]["messages"] == [vars(m) for m in local.calls[0][1].messages]
    assert len(captured) == len(local.calls) == 1 and pin["digest"]
    assert "tools" not in captured[0] and captured[0]["model"] == "second"
