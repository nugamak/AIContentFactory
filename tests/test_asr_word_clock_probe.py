import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/oss-probes"))
from compare_asr_word_clock import align, score


@pytest.mark.parametrize(("ref", "obs", "ops"), [
    (["Yes", "yes", "go."], ["yes", "go!"], ["deletion", "equal", "equal"]),
    (["the", "lake"], ["a", "small", "lake"], ["insertion", "substitution", "equal"]),
    ([], ["go"], ["insertion"]),
    (["go"], [], ["deletion"]),
])
def test_align_keeps_word_indices_and_counts(ref, obs, ops):
    edits = align([[w] for w in ref], [[w] for w in obs])
    assert [op for op, _, _ in edits] == ops
    assert [i for _, i, _ in edits if i is not None] == list(range(len(ref)))
    assert [j for _, _, j in edits if j is not None] == list(range(len(obs)))


def test_padding_and_frame_cutoff_are_applied_to_both_boundaries():
    line = {"native_ms": [["one", 0, 100], ["two", 100, 200]],
            "asr_ms": {"0": [["one", 41, 141], ["two", 142, 200]],
                       "500": [["one", 541, 641], ["wrong", 642, 700]]}}
    result = score({"lines": {"test": line}})
    assert result["0"]["both_within_one_frame_24fps"] == 1
    assert result["0"]["onset"]["p95_absolute_ms"] == 42
    assert result["500"]["onset"]["median_signed_ms"] == 41
    assert result["500"]["both_within_one_frame_24fps"] == 1
    assert result["500"]["wer"] == .5


def test_two_real_captures_use_the_same_reference_audio_and_events():
    control, factory = [json.loads((ROOT / "docs/oss" / name).read_bytes())
                        for name in ("ASR_WORD_CLOCK_CAPTURE.json", "ASR_WORD_CLOCK_FACTORY.json")]
    assert control["model"] == factory["model"]
    assert control["model"]["hashes_verified"]
    assert not control["options"]["vad_filter"]
    assert factory["options"]["vad_filter"]
    assert control["lines"].keys() == factory["lines"].keys()
    for name in control["lines"]:
        for field in ("prompt", "native_ms", "wav_sha256"):
            assert control["lines"][name][field] == factory["lines"][name][field]
    for packet in control, factory:
        for result in score(packet).values():
            assert result["reference_words"] == 56
            assert 0 < result["both_within_one_frame_24fps"] < result["matched"]
