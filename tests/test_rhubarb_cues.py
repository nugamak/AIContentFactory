from importlib import import_module
import hashlib
import json
import wave

import pytest

sample_track = import_module("tools.pose-motion.fixtures.rhubarb_cues").sample_track


def track(*entries, duration=0.75):
    return {"metadata": {"duration": duration}, "mouthCues": [
        {"start": start, "end": end, "value": shape} for start, end, shape in entries
    ]}


def test_boundary_frames_select_the_next_cue_and_pad_with_rest():
    doc = track((0, .25, "A"), (.25, .48, "B"), (.48, .75, "F"))
    assert sample_track(doc, 12000, 16000, 24) == ["A"]*6 + ["B"]*6 + ["F"]*6 + ["X"]*6


@pytest.mark.parametrize("doc", [
    track((0, .20, "A"), (.21, .75, "B")),
    track((0, .25, "A"), (.24, .75, "B")),
    track((0, .75, "Z")),
    track((0, .751, "B")),
    track((0, .50, "B")),
    track((0, 0, "X"), (0, .75, "A")),
    track((0, .80, "X"), duration=.80),
])
def test_invalid_cue_or_audio_duration_is_rejected(doc):
    with pytest.raises(ValueError):
        sample_track(doc, 12000, 16000, 24)


def test_actual_pcm_must_fit_the_take_even_for_a_subcentisecond_overrun():
    with pytest.raises(ValueError):
        sample_track(track((0, 1, "X"), duration=1), 16001, 16000, 24)


native_track = import_module("tools.pose-motion.fixtures.piper_cues").sample_packet


def native_packet():
    return {"version": 1, "wav_sha256": "a"*64, "sample_rate": 2400, "sample_count": 1000,
            "phonemes": [["^", 100], ["ˈ", 100], ["aɪ", 400], ["ː", 100], ["u", 200], ["$", 100]]}


def test_native_stress_diphthong_length_and_rest_follow_sample_positions():
    assert native_track(native_packet(), "a"*64, 2400, 1000, 12) == list("XDDDBBBFFXXX")


@pytest.mark.parametrize("changes", [
    {"wav_sha256": "b"*64}, {"sample_rate": 16000}, {"sample_count": 999},
    {"phonemes": [["i", 999]]}, {"phonemes": [["i", -1], ["u", 1001]]},
    {"phonemes": [["ˈ", 1000]]}, {"phonemes": [["unknown", 1000]]},
])
def test_native_track_rejects_mismatched_wav_or_invalid_tokens(changes):
    with pytest.raises(ValueError):
        native_track({**native_packet(), **changes}, "a"*64, 2400, 1000, 12)


aligned_audio = import_module("tools.voice-listening.join_alignments")


def write(path, pcm):
    with wave.open(str(path), "wb") as track:
        track.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        track.writeframes(pcm)


@pytest.fixture
def timed_parts(tmp_path):
    a, b = tmp_path/"a.wav", tmp_path/"b.wav"
    first, second = b"\x0f\x02"*40, b"\x14\x08"*56
    for path, data, phone in ((a, first, "ɑ"), (b, second, "m")):
        write(path, data)
        amount = len(data)//2
        packet = {"version":1, "voice":"fixture", "wav_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
                  "sample_rate":8000, "sample_count":amount, "phonemes":[[phone, amount]]}
        path.with_suffix(".alignment.json").write_text(json.dumps(packet), encoding="utf-8")
    return a, b, first, second


def test_combined_alignment_is_bound_to_source_pcm_and_exact_silences(tmp_path, timed_parts):
    join = aligned_audio.join
    a, b, first, second = timed_parts
    target = tmp_path/"joined.wav"
    gap = bytes(16)
    write(target, first+gap+second+gap)
    result = join(target, [a, b], 1)
    assert result["phonemes"] == [["ɑ", 40], ["sil", 8], ["m", 56], ["sil", 8]]
    assert result["wav_sha256"] == hashlib.sha256(target.read_bytes()).hexdigest()
    with pytest.raises(ValueError):
        join(target, [b, a], 1)
    write(target, first+b"\x01\x00"+gap[2:]+second+gap)
    with pytest.raises(ValueError):
        join(target, [a, b], 1)


def test_create_narration_at_daily_limit_and_refuse_overwrite(tmp_path, timed_parts):
    a, b, first, second = timed_parts
    output = tmp_path / "take"
    # 96 spoken samples and two 59,952-sample pauses give exactly 15 seconds at 8 kHz.
    aligned_audio.compose(output, [a, b], 7494)
    target = output / "narration.wav"
    packet = json.loads(target.with_suffix(".alignment.json").read_bytes())
    assert packet == aligned_audio.join(target, [a, b], 7494)
    assert packet["sample_count"] == 15 * 8000
    assert aligned_audio.read_pcm(target)[1] == first + bytes(119904) + second + bytes(119904)
    with pytest.raises(FileExistsError):
        aligned_audio.compose(output, [b, a], 0)
    with pytest.raises(ValueError, match="exceeds 15 seconds"):
        aligned_audio.compose(tmp_path / "long", [a, b], 7495)
    assert not (tmp_path / "long").exists()


@pytest.mark.parametrize("changes", [{"voice":"different"}, {"voice":None}, {"wav_sha256":"0"*64},
                                    {"phonemes":[[None,56]]}, {"sample_rate":44100}])
def test_invalid_timing_cannot_leave_a_partial_narration(tmp_path, timed_parts, changes):
    a, b, _, _ = timed_parts
    source = b.with_suffix(".alignment.json")
    source.write_text(json.dumps({**json.loads(source.read_bytes()), **changes}), encoding="utf-8")
    with pytest.raises(ValueError):
        aligned_audio.compose(tmp_path / "take", [a, b], 20)
    assert not (tmp_path / "take").exists()
