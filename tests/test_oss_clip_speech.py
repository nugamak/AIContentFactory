"""The offline probe must never need the ASR extra, weights or a source film for unit tests."""

from copy import deepcopy
import hashlib
from pathlib import Path
import sys

import pytest

from factory.backend.asr.config import asr_config
from factory.backend.asr.types import Interval, SpanResult

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/oss-probes"))
import probe_clip_speech as probe

S = probe.SECOND
OPTIONS = asr_config(ROOT / "configs").decode_options()
AUDIO = range(16_000 * 65)
DOC = {
    "duration_us": 65*S, "language": "ru", "speech_intervals_us": [[2*S, 4*S], [24*S, 25*S]],
    "segments": [{"start_us": 2*S, "end_us": 25*S, "text": "never pass this as a prompt",
                  "words": [{"start_us": 3*S, "end_us": 5*S}, {"start_us": 23*S, "end_us": 24*S}]}],
}


class Engine:
    def __init__(self, events):
        self.events = events
        self.loads = 0
        self.reads = []

    def detect_speech(self, data, options):
        if data is AUDIO:
            assert options == OPTIONS
            return [Interval(*x) for x in DOC["speech_intervals_us"]]
        assert options.vad_speech_pad_ms == 0
        assert options.vad_threshold == OPTIONS.vad_threshold
        return self.events

    def load(self):
        self.loads += 1

    def transcribe_span(self, samples, span, options, *, language):
        assert samples is AUDIO and language == "ru" and options == OPTIONS
        self.reads.append((span.start_us, span.end_us))
        return SpanResult()


def test_bridging_segment_does_not_hide_gap_and_duplicate_clips_share_reads():
    engine = Engine([Interval(19*S, 20*S)])
    doc = deepcopy(DOC)
    clip = Interval(2*S, 25*S)
    result = probe.inspect(engine, AUDIO, doc, OPTIONS, [clip, clip])
    assert doc == DOC
    assert engine.loads == 1
    assert engine.reads == [(13*S, 23*S), (15*S, 23*S), (17*S, 23*S)]
    assert result["clips"][0] == result["clips"][1]
    check, = result["clips"][0]["checks"]
    assert check["gap"] == {"start_us": 5*S, "end_us": 23*S}
    assert check["local_unpadded"] == [{"start_us": 21*S, "end_us": 22*S}]
    assert check["reads"] == list(range(len(engine.reads)))
    assert not check["skipped_budget"]
    assert all(not x["result"]["segments"] for x in result["unverified_reads"])


@pytest.mark.parametrize("events", [[], [Interval(2*S, 4*S)], [Interval(20*S, 22*S)], [Interval(7*S, 7*S)]])
def test_no_isolated_trigger_does_not_load_decoder(events):
    engine = Engine(events)
    report = probe.inspect(engine, AUDIO, DOC, OPTIONS, [Interval(2*S, 25*S)])
    assert not engine.loads and not engine.reads and not report["unverified_reads"]


def test_non_aligned_start_uses_first_sample_on_source_clock():
    engine = Engine([Interval(4*S, 5*S)])
    report = probe.inspect(engine, AUDIO, DOC, OPTIONS, [Interval(2*S+99, 25*S)])
    assert report["clips"][0]["checks"][0]["local_unpadded"] == [
        {"start_us": 6*S + 62, "end_us": 7*S + 62}]


def test_short_context_cannot_multiply_the_same_read():
    assert probe.windows(Interval(0, 4*S), [Interval(S, 2*S), Interval(2*S, 3*S)]) == [(0, 4*S)]
    assert list(probe.gaps(Interval(S, 8*S), [(0, 2*S), (3*S, 3*S), (5*S, 12*S)])) == [Interval(2*S, 5*S)]


def test_budget_omissions_are_explicit():
    engine = Engine([Interval(i*S, i*S+S//2) for i in range(1, 59)])
    report = probe.inspect(engine, AUDIO, DOC, OPTIONS, [Interval(0, 60*S)])
    assert len(engine.reads) == probe.MAX_READS
    assert any(g["skipped_budget"] for g in report["clips"][0]["checks"])


@pytest.mark.parametrize("cuts", [[], [Interval(0, 0)], [Interval(0, 61*S)], [Interval(64*S, 66*S)],
                                  [Interval(0, S)]*6])
def test_reject_out_of_bounds_requests(cuts):
    with pytest.raises(ValueError, match="source cuts"):
        probe.inspect(Engine([]), AUDIO, DOC, OPTIONS, cuts)


def test_wrong_run_or_changed_bytes_stop_comparison(tmp_path):
    with pytest.raises(ValueError, match="source VAD"):
        probe.inspect(Engine([]), AUDIO, dict(DOC, speech_intervals_us=[]), OPTIONS, [Interval(0, 5*S)])
    path = tmp_path / "сигнал 1"
    path.write_bytes(b"pcm")
    expected = hashlib.sha256(path.read_bytes()).hexdigest()
    probe.check_digest(path, expected)
    path.write_bytes(b"PCM")
    with pytest.raises(ValueError, match="Digest mismatch"):
        probe.check_digest(path, expected)
