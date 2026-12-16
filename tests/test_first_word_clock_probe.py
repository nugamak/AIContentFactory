"""No ASR package, model, media download or application DB needed."""
from dataclasses import replace
from pathlib import Path
import sys

import pytest

from asr_helpers import S, StubBackend, config, interval, segment, word
from factory.backend.asr.types import SpanResult

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/oss-probes"))
import check_first_word_clock as probe

OPTIONS = config().decode_options()
BLOCKS = [interval(0, 2), interval(5, 6)]
VAD = [word(1, 1, " Да,"), word(5.3, 5.9, " конечно!")]
SPAN = [word(4.8, 5.4, "да"), word(5.4, 5.8, "конечно")]


def test_two_raw_clocks_keep_the_zero_and_the_anchor_before_sanitisation():
    result, = probe.alerts(VAD, SPAN, BLOCKS, 6*S)
    assert result == {
        "action": "LISTEN_ONLY", "reason": "ZERO_DURATION", "words": [" Да,", " конечно!"],
        "vad_us": [[S, S], [5_300_000, 5_900_000]],
        "contiguous_us": [[4_800_000, 5_400_000], [5_400_000, 5_800_000]],
        "retained_blocks": [0, 1],
    }
    assert VAD[0].start_us == VAD[0].end_us == S
    crossing = [word(1, 2.2, "да"), VAD[1]]
    alert, = probe.alerts(crossing, SPAN, BLOCKS, 6*S)
    assert alert["reason"] == "WORD_CROSSES_VAD_BREAK"


@pytest.mark.parametrize(("normal", "other"), [
    (VAD * 2, SPAN), (VAD, SPAN * 2), (VAD, []),
    (VAD, [SPAN[0], word(5.4, 5.8, "нет")]),
    (VAD, [SPAN[0], word(5.4, 5.4, "..."), SPAN[1]]),
    (VAD, [word(4.8, 4.8, "да"), SPAN[1]]),
    (VAD, [SPAN[0], word(5.4, 6.6, "конечно")]),
    (VAD, [SPAN[0], word(5.9, 6, "конечно")]),
    (VAD, [word(1.1, 1.2, "да"), SPAN[1]]),
    ([word(1, 1.3, "да"), VAD[1]], SPAN),
    ([VAD[0], word(5.3, 5.9, "да")], [SPAN[0], word(5.4, 5.8, "да")]),
])
def test_exclude_ordinary_pauses_and_unreliable_matches(normal, other):
    assert not list(probe.alerts(normal, other, BLOCKS, 7*S))


@pytest.mark.parametrize(("blocks", "normal", "other", "cause"), [
    # Timing-only captures in milliseconds. Use neutral labels in place of speech.
    ([(7312, 10096), (24624, 25712)], [(9600, 9600), (24130, 25270)],
     [(23620, 24420), (24420, 25220)], "ZERO_DURATION"),  # clip 5
    ([(0, 3152), (3248, 4480)], [(2180, 3060), (3160, 3840)],
     [(3240, 3680), (3680, 3820)], "WORD_CROSSES_VAD_BREAK"),  # IS1009a at 330 s
    ([(0, 3344), (24240, 25232)], [(1780, 1960), (22860, 25780)],
     [(24960, 25480), (25480, 26000)], "WORD_CROSSES_VAD_BREAK"),  # TS3003a at 660 s
])
def test_recorded_starts_at_a_vad_break_only_propose_listening(blocks, normal, other, cause):
    def pair(values):
        return [probe.Word(a*1000, b*1000, token) for (a, b), token in zip(values, ("one", "two"))]

    speech = [probe.Interval(a*1000, b*1000) for a, b in blocks]
    cue, = probe.alerts(pair(normal), pair(other), speech, 30*S)
    assert cue["action"] == "LISTEN_ONLY" and cue["reason"] == cause
    assert cue["vad_us"][0][0] == normal[0][0]*1000
    assert cue["contiguous_us"][0][0] == other[0][0]*1000


@pytest.mark.parametrize(("second_start", "blocks", "support"), [
    # TS3003a, 660 s cut. Midpoint in block 1, continuous onset in block 2.
    (22_860_000, [(24.24, 25.232), (25.456, 26.864)], 2),
    (22_860_000, [(24.24, 26.864)], 1),
    (22_860_000, [(24.24, 25.48), (25.6, 26.864)], None),  # in a gap
    (22_860_000, [(24.24, 25.48), (25.48, 26.864)], 2),  # half-open
    (23_240_000, [(24.24, 26.864)], None),  # exactly one second
    (23_239_999, [(24.24, 26.864)], 1),
])
def test_stable_anchor_end_can_mask_an_early_onset_in_the_same_cue(second_start, blocks, support):
    speech = [interval(0, 3.344)] + [interval(*bounds) for bounds in blocks]
    original = [word(1.78, 1.96, "one"), probe.Word(second_start, 25_780_000, "two")]
    continuous = [word(24.96, 25.48, "one"), word(25.48, 26, "two")]
    cue, = probe.alerts(original, continuous, speech, 30*S)
    assert cue["retained_blocks"] == [0, 1]
    assert cue["action"] == "LISTEN_ONLY" and cue["reason"] == "WORD_CROSSES_VAD_BREAK"
    assert cue["vad_us"][1] == [second_start, 25_780_000]
    assert cue["contiguous_us"][1] == [25_480_000, 26*S]
    if support is None:
        assert "second_word_check" not in cue
    else:
        assert cue["second_word_check"] == {
            "reason": "ONSET_BEFORE_RETAINED_BLOCK",
            "lead_us": 24_240_000 - second_start,
            "contiguous_onset_block": support,
        }
    # An unstable end or repeated pair cannot create a standalone second-word warning.
    assert not list(probe.alerts(original, [continuous[0], word(25.48, 26.5, "two")], speech, 30*S))
    assert not list(probe.alerts(original, continuous*2, speech, 30*S))


def test_intervening_speech_must_intersect_the_alternative():
    blocks = [BLOCKS[0], interval(5, 5.2), interval(5.45, 6)]
    hit, = probe.alerts(VAD, SPAN, blocks, 6*S)
    assert hit["retained_blocks"] == [0, 2]
    blocks[1] = interval(4, 4.5)
    assert not list(probe.alerts(VAD, SPAN, blocks, 6*S))


def test_detect_language_once_and_read_the_identical_clip_twice():
    class Recording(StubBackend):
        loaded = 0

        def load(self):
            self.loaded += 1

        def transcribe(self, samples, *args, **kwargs):
            self.samples = samples
            return super().transcribe(samples, *args, **kwargs)

        def transcribe_span(self, samples, *args, **kwargs):
            assert samples is self.samples
            return super().transcribe_span(samples, *args, **kwargs)

    engine = Recording(speech=BLOCKS, segments=[segment(0, VAD)],
                       span=lambda _: SpanResult((segment(0, SPAN),)))
    result = probe.compare(engine, range(9*16_000), OPTIONS, 2*S, 8*S, None)
    assert engine.loaded == 1 and engine.samples == range(32_000, 128_000)
    assert engine.main_calls == [(OPTIONS, None)]
    assert engine.span_calls == [(interval(0, 6), OPTIONS, "ru")]
    assert result["clip_origin_us"] == 2*S and result["duration_us"] == 6*S
    assert result["time_domain"] == "CLIP" and result["alerts"][0]["vad_us"][0] == [S, S]


def test_no_gap_needs_no_decoder_and_invalid_cuts_fail_closed():
    engine = StubBackend(speech=BLOCKS[:1])
    samples = range(32*16_000)
    result = probe.compare(engine, samples, OPTIONS, S, 31*S, None)
    assert result["status"] == "NO_VAD_BREAK" and result["alerts"] == []
    for start, end in [(-1, S), (S, S), (0, 30*S + 1), (31*S, 33*S)]:
        with pytest.raises(ValueError):
            probe.compare(engine, samples, OPTIONS, start, end, None)
    for option in ("word_timestamps", "vad_filter"):
        with pytest.raises(ValueError):
            probe.compare(engine, samples, replace(OPTIONS, **{option: False}), 0, S, None)
    assert not engine.main_calls and not engine.span_calls


def test_wrong_digest_aborts_before_parsing_audio_or_model(monkeypatch, tmp_path):
    wav = tmp_path / "not-a-wav"
    wav.write_bytes(b"incorrect clip")
    monkeypatch.setattr(sys, "argv", ["probe", str(wav), "missing", "--sha256", "0"*64, "--clip", "0", "1"])
    with pytest.raises(ValueError, match="digest"):
        probe.main()
