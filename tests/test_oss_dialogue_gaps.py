"""Synthetic, offline checks for the optional probe. No model or media required."""

import copy
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from selection_helpers import doc_from_words

path = Path(__file__).resolve().parents[1] / "tools/oss-probes/dialogue_gaps.py"
spec = importlib.util.spec_from_file_location("dialogue_gaps", path)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)
S = 1_000_000


def example():
    return doc_from_words([(0, S, "Earlier.", .86), (10*S, 11*S, "Later.", .93)], duration_us=12*S)


def span(offset=0, reply="Yes!", confidence=.9):
    sample = doc_from_words([(4*S + offset, 5*S + offset, "Ready?", confidence),
                             (5*S + offset, 6*S + offset, reply, confidence)], duration_us=12*S)
    sample["segments"][0]["flags"] = ()
    return sample["segments"]


def project(doc, reads):
    return probe.recover(doc, [(1, 4*S, 6*S, "Ready? Yes!")], [(2*S, 9*S, reads)])


def test_two_reads_fill_only_wordless_gap_without_touching_input():
    original = example()
    saved = copy.deepcopy(original)
    shadow, decisions = project(original, [span(), span(30_000)])
    assert original == saved
    assert decisions[0]["status"] == "proposed"
    assert shadow["speech_intervals_us"] == original["speech_intervals_us"]
    assert [s["text"] for s in shadow["segments"]] == ["Earlier.", "Ready? Yes!", "Later."]
    assert project(shadow, [span(), span()])[0] == shadow
    assert probe.compare(shadow, [["absent"]])["focus"] == [None]


@pytest.mark.parametrize("reads", [
    [], [span()], [span(), span(reply="Maybe.")], [span(), span(800_000)],
    [span() + span(), span()], [span(), span(confidence=.05)],
])
def test_unconfirmed_text_does_not_change_anything(reads):
    assert project(example(), reads)[0] == example()


def test_vad_or_existing_word_always_wins():
    original = example()
    original["speech_intervals_us"] = [[4*S, 5*S]]
    assert project(original, [span(), span()])[0] == original
    original = example()
    original["segments"][0]["words"][0]["end_us"] = 4*S + 1
    assert project(original, [span(), span()])[0] == original


def test_overlapping_windows_keep_reply_and_no_quota_filler():
    words = [SimpleNamespace(text=t, start_us=i*S, end_us=(i+1)*S)
             for i, t in enumerate(["Testing", "the", "audio?", "All", "good.", "Another", "topic."])]
    view = SimpleNamespace(words=words)
    def cut(n):
        return SimpleNamespace(first=0, end=n, start_us=0, end_us=n*S)

    eligible = [(cut(3), 500), (cut(5), 110), (cut(7), 120)]
    assert probe.choose(view, eligible, ["audio"])["end_us"] == 5*S
    assert probe.choose(view, eligible[:1], ["audio"]) is None
    assert probe.choose(view, eligible, ["another", "testing"]) is None
    assert probe.choose(view, eligible, ["different"]) is None


def test_bad_digest_and_overlapping_labels_are_refused(tmp_path):
    p = tmp_path / "source.txt"
    p.write_bytes(b"sample")
    with pytest.raises(ValueError):
        probe.checked(p, "0"*64)
    cue = b"1\n00:00:01,000 --> 00:00:02,000\nTwo words\n"
    with pytest.raises(ValueError):
        list(probe.cues(cue + b"\n" + cue))
