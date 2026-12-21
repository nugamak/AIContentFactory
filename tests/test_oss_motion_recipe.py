"""No provider, network, executable package or downloaded asset needed."""
import importlib.util
import json
from pathlib import Path

import pytest

from factory.backend.core.ids import hash_payload

SPEC = importlib.util.spec_from_file_location(
    "kd_motion_recipe", Path(__file__).parents[1] / "tools/oss-probes/motion_recipe.py")
motion = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(motion)
COPY = {
    "ru": {"subject": "Студия цвета", "headline": "Как различить три состояния?",
           "evidence": "Синий — работа. Зелёный — результат.", "action": "Сравните три кадра."},
    "en": {"subject": "Colour study", "headline": "Track three states",
           "evidence": "Blue for progress. Green for done.", "action": "Compare the frames."},
}


def sample(language):
    # Shape captured from the pinned planner. The acceptance also accepts its exact stdout.
    c = COPY[language]
    return dict(status="plan-only", subject=c["subject"], design="DESIGN.md", unit="seconds", audio="silent",
                scenes=[dict(id="promise", start=0, end=3, input="headline", typeRole="typography.h1", text=c["headline"]),
                        dict(id="proof", start=3, end=8, input="evidence", typeRole="typography.body", text=c["evidence"]),
                        dict(id="close", start=8, end=12, input="action", typeRole="typography.body", text=c["action"])])


@pytest.mark.parametrize("language", COPY)
def test_motion_plan_requires_exact_timing_confirmation(language):
    source = json.dumps(sample(language)).encode()
    c = COPY[language]
    proposal = motion.preview(source, c, language)
    assert [s["original_s"] for s in proposal["shots"]] == [[0, 3], [3, 8], [8, 12]]
    assert [s["proposed_s"] for s in proposal["shots"]] == [[0, 5], [5, 10], [10, 15]]
    with pytest.raises(ValueError):
        motion.draft(source, c, language, confirmed_preview_sha256=None)
    pin = hash_payload(proposal)
    assert [s["action"] for s in motion.draft(source, c, language, confirmed_preview_sha256=pin)] == [
        c["headline"], c["evidence"], c["action"]]
    with pytest.raises(ValueError):
        motion.draft(source + b" ", c, language, confirmed_preview_sha256=pin)
    with pytest.raises(ValueError):
        motion.draft(source, c, "ru" if language == "en" else "en", confirmed_preview_sha256=pin)


@pytest.mark.parametrize("change", [
    {"start": False}, {"end": 3.0}, {"end": 4}, {"text": "Other copy"}, {"id": "proof"},
    {"command": "ignored"}, {"rights": "OWN"}, {"path": "file.txt"}, {"provider": "remote"},
])
def test_modified_row(change):
    s = sample("en")
    s["scenes"][0].update(change)
    with pytest.raises(ValueError):
        motion.preview(json.dumps(s).encode(), COPY["en"], "en")


def test_forbid_implicit_actions_and_ambiguous_input():
    s = sample("ru")
    for data in [b"{}", b"x" * 8193, b'{"a":1,"a":2}', b"\xff",
                 json.dumps({**s, "audio": "add"}).encode(),
                 json.dumps({**s, "scenes": s["scenes"][::-1]}).encode(),
                 json.dumps({**s, "execute": True}).encode()]:
        with pytest.raises(ValueError):
            motion.preview(data, COPY["ru"], "ru")
    for value in ["  ", "x" * 33, "https://example.invalid", "t\nx", r"\\server\file", "x%{pts}"]:
        with pytest.raises(ValueError):
            motion.preview(json.dumps(s).encode(), dict(COPY["ru"], action=value), "ru")


def test_foreign_or_unlicensed_insert_rejected():
    with pytest.raises(ValueError):
        motion.style_630(b"not the original", b"")
    with pytest.raises(ValueError):
        motion.preview(json.dumps(sample("ru")).encode(), COPY["ru"], "ru", insert=(b"replacement", b"MIT"))
