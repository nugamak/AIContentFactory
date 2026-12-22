"""Negative cases for the optional, read-only silent projection."""
from io import BytesIO

import pytest

from factory.backend.review.silent_preview import _boxes, _sound_offset


def box(kind, data=b""):
    return (len(data) + 8).to_bytes(4, "big") + kind + data


def track(kind):
    return box(b"trak", box(b"mdia", box(b"hdlr", bytes(8) + kind)))


def movie(*children):
    return box(b"ftyp") + box(b"mdat", b"trak soun") + box(b"moov", b"".join(children))


video = track(b"vide")
audio = track(b"soun")


@pytest.mark.parametrize("data", [
    b"", movie(audio, video)[:-1], movie(video), movie(audio, audio),
    movie(video, video), movie(audio, video, audio), movie(audio, video, box(b"mvex")),
    movie(video, track(b"")), movie(video, track(b"text")),
    movie(video, audio) + box(b"moof"), movie(video, audio) + bytes(8),
    movie(video, audio) + box(b"moov"), movie(audio, video) + box(b"free") * 40,
])
def test_unsupported_layout_fails_closed(tmp_path, data):
    path = tmp_path / "master.mp4"
    path.write_bytes(data)
    with pytest.raises(ValueError):
        _sound_offset(path)
    assert path.read_bytes() == data


def test_skip_sample_data_by_offset(tmp_path):
    path = tmp_path / "master.mp4"
    data = movie(audio, video)
    path.write_bytes(data)
    assert _sound_offset(path) == data.index(audio) + 4
    stream = BytesIO((2**31).to_bytes(4, "big") + b"mdat")
    assert list(_boxes(stream, 0, 2**31)) == [(b"mdat", 0, 2**31)]
    assert stream.tell() == 8
