from importlib import import_module

import pytest


captions = import_module("tools.oss-probes.rhvoice_slt").captions


def test_native_captions_preserve_literal_text_and_gaps():
    prompt = "Look. A&B <now>."
    starts = [(0, 5, 0), (6, 3, 300), (10, 6, 590)]
    ends = [(0, 5, 120), (6, 3, 560), (10, 6, 900)]
    assert captions(prompt, starts, ends, 1000, 1000) == (
        "WEBVTT\n\n00:00:00.000 --> 00:00:00.120\nLook.\n\n"
        "00:00:00.300 --> 00:00:00.900\nA&amp;B &lt;now&gt;.\n"
    )
    assert captions(prompt, starts, ends, 1000, 1000, format="srt") == (
        "1\n00:00:00,000 --> 00:00:00,120\nLook.\n\n"
        "2\n00:00:00,300 --> 00:00:00,900\nA&amp;B &lt;now&gt;.\n"
    )


@pytest.mark.parametrize("starts,ends", [
    ([(0, 1, 0), (0, 1, 90)], [(0, 1, 90), (0, 1, 150)]),
    ([(0, 1, 0), (2, 1, 50)], [(0, 1, 90), (2, 1, 150)]),
    ([(0, 1, 0), (2, 1, 95)], [(0, 1, 90)]),
    ([(0, 1, 0), (2, 1, 95)], [(0, 1, 90), (2, 1, 250)]),
])
def test_bad_event_pair_cannot_bind_a_caption_to_the_wrong_word_or_time(starts, ends):
    with pytest.raises(ValueError):
        captions("I I", starts, ends, 1000, 200)
