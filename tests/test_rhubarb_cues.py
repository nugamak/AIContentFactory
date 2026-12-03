from importlib import import_module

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
