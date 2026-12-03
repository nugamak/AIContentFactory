import hashlib
import json
import sys
import wave
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/oss-probes"))
from slt_excerpt import choose_span, extract


def take(directory):
    directory.mkdir()
    rate = 24000
    pcm = bytes(range(250)) * 192
    wav = directory / "line.wav"
    with wave.open(str(wav), "wb") as track:
        track.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        track.writeframes(pcm)
    row = {"prompt": "One two three", "frames": rate, "sample_rate": rate,
           "wav_sha256": hashlib.sha256(wav.read_bytes()).hexdigest(),
           "word_starts": [[0, 3, 0], [4, 3, 7200], [8, 5, 19200]],
           "word_ends": [[0, 3, 4800], [4, 3, 14400], [8, 5, rate]]}
    receipt = {"voice": "Slt", "version": "test", "samples": {"line": row}}
    (directory / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
    return pcm, row


def test_extracted_pcm_subtitles_and_rebased_events(tmp_path):
    source, output = tmp_path / "source", tmp_path / "cut"
    pcm, row = take(source)
    assert choose_span(row, 2, 2, 600, 600) == (4800, 19200)
    assert choose_span(row, 2, 2, 601, 700) is None
    assert choose_span(row, 2, 2, 100, 299) is None
    assert choose_span(row, 1, 3, 1000, 1000) == (0, 24000)
    silent_event = {**row, "word_ends": row["word_starts"]}
    assert choose_span(silent_event, 2, 2, 10, 300) is None
    result = extract(source, "line", output, 2, 2, 450, 450)
    a, b = result["sample_range"]
    with wave.open(str(output / "line.wav")) as audio:
        assert audio.getnframes() == 10800
        assert audio.readframes(10800) == pcm[a*2:b*2]
    saved = json.loads((output / "receipt.json").read_bytes())["samples"]["line"]
    assert saved["word_starts"] == [[0, 3, 7200-a]]
    assert saved["word_ends"] == [[0, 3, 14400-a]]
    assert (output / "line.srt").read_text().endswith("two\n")
    for ext in ("srt", "vtt", "wav"):
        assert saved[f"{ext}_sha256"] == hashlib.sha256((output / f"line.{ext}").read_bytes()).hexdigest()


def test_impossible_cut_and_changed_voice_leave_no_output(tmp_path):
    source, output = tmp_path / "source", tmp_path / "cut"
    take(source)
    with pytest.raises(ValueError, match="cannot fit"):
        extract(source, "line", output, 1, 3, 10, 450)
    assert not output.exists()
    with (source / "line.wav").open("ab") as edited:
        edited.write(b"changed")
    with pytest.raises(ValueError, match="differs"):
        extract(source, "line", output, 1, 3, 950, 1200)
    assert not output.exists()
