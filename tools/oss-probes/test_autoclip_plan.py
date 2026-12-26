"""Offline AutoClip projection only. Does not require AutoClip or call another service."""
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256

import pytest
from tests.selection_helpers import build_doc, make_view

from factory.backend.review import captions, editdoc, pause_cuts
from autoclip_plan import control_pack, prepare, verify_srt


def control(language="en", compact=True):
    a, b = ("Старт", "Готово") if language == "ru" else ("Start", "Done")
    view = make_view(build_doc([(12.1, a), (1.7, b)], duration_s=40, language=language))
    source = {"artifact_id": "input", "sha256": "a" * 64}
    transcript = {"artifact_id": "words", "sha256": view.transcript_sha256}
    clock = pause_cuts.plan(view, 12_000_000, 15_000_000) if compact else None
    doc = editdoc.build(source=source, transcript=transcript, first_word=0, last_word=1,
                        start_us=12_000_000, end_us=15_000_000, algo=editdoc.EDIT_ALGO,
                        framing_policy="CENTER", captions=captions.enabled(4), compact=clock)
    version = {"id": "test_edit", "account_id": "test", "content_item_id": "clip",
               "payload": doc, "payload_sha256": editdoc.payload_sha256(doc)}
    return dict(account_id="test", item_id="clip", edit_id=version["id"], edit_sha256=version["payload_sha256"],
                version=version, source=source, transcript=transcript, view=view, video_end_us=view.duration_us)


@pytest.mark.parametrize("language", ["en", "ru"])
@pytest.mark.parametrize("compact", [True, False])
def test_keep_source_clock_and_refuse_review_subtitles(language, compact):
    case = control(language, compact)
    doc = case["version"]["payload"]
    before = deepcopy(doc)
    result, srt = prepare(**case)
    verify_srt(result["binding"], srt.encode())
    assert doc == before and prepare(**case) == (result, srt)
    assert "00:00:14,100" in srt and ("Готово" if language == "ru" else "Done") in srt
    assert result["binding"]["clock"] == "SOURCE" and result["export_kits"] is False
    assert result["prepare"] == {"transcribe": False, "extract_keyframes": False}
    spans = result["plan"]["clips"][0]["scenes"]
    assert spans[0]["start"] == 12 and spans[-1]["end"] == 15
    assert len(spans) == (2 if compact else 1)
    if compact:
        assert spans[0]["end"] == float(12 + Fraction(17, 30))
        assert spans[1]["start"] == float(12 + Fraction(58, 30))
    wrong = captions.subrip(doc["captions"], case["view"], doc["range"], timeline=editdoc.timeline(doc))
    with pytest.raises(ValueError, match="sidecar"):
        verify_srt(result["binding"], wrong.encode())


@pytest.mark.parametrize("field", ["account_id", "item_id", "edit_id", "edit_sha256", "source", "transcript"])
def test_stale_or_cross_account_input(field):
    case = control()
    case[field] = {**case[field], "sha256": "f" * 64} if isinstance(case[field], dict) else "different"
    with pytest.raises(ValueError, match="scope"):
        prepare(**case)


def test_refuse_mutated_or_incompatible_settings():
    case = control()
    version = case["version"]
    doc = version["payload"]
    doc["framing"]["policy"] = "FIT_BLUR"
    with pytest.raises(ValueError, match="scope"):
        prepare(**case)
    version["payload_sha256"] = case["edit_sha256"] = editdoc.payload_sha256(doc)
    with pytest.raises(ValueError, match="CENTER"):
        prepare(**case)


def test_refuse_invented_gap_and_short_scene():
    case = control()
    version = case["version"]
    doc = version["payload"]
    doc["pause_cuts"]["cuts"] = [[2, 50]]
    version["payload_sha256"] = case["edit_sha256"] = editdoc.payload_sha256(doc)
    with pytest.raises(ValueError, match="pause mapping"):
        prepare(**case)
    doc["range"]["start_us"] = 12_100_000
    doc["pause_cuts"] = pause_cuts.plan(case["view"], 12_100_000, 15_000_000).payload()
    version["payload_sha256"] = case["edit_sha256"] = editdoc.payload_sha256(doc)
    with pytest.raises(ValueError, match="Unrepresentable"):
        prepare(**case)



def test_pack_and_inward_millisecond_edges_preserve_corrected_text():
    case = control(compact=False)
    case["view"] = make_view(build_doc([(12.10105, "Start"), (1.7, "End")], duration_s=40))
    version = case["version"]
    doc = version["payload"]
    doc["range"].update(start_us=12_101_050, end_us=14_401_050)
    doc["captions"]["overrides"] = {"1": "Итог"}
    version["payload_sha256"] = case["edit_sha256"] = editdoc.payload_sha256(doc)
    result, srt = prepare(**case)
    digest = "9181d5cb3c571456e6f404f670046a6fd27d4334018d9ff3b034289bec3857d0"
    assert result["binding"]["style_zip_sha256"] == digest == sha256(control_pack()).hexdigest()
    assert srt.splitlines()[1] == "00:00:12,102 --> 00:00:12,410"
    assert srt.splitlines()[-2:] == ["00:00:14,100 --> 00:00:14,401", "Итог"]
    doc["range"]["start_us"] += 1
    version["payload_sha256"] = case["edit_sha256"] = editdoc.payload_sha256(doc)
    with pytest.raises(ValueError, match="Partial words"):
        prepare(**case)


def test_refuse_truncated_preview_text():
    case = control(compact=False)
    version = case["version"]
    version["payload"]["captions"]["overrides"] = {"1": "&" * 50}
    version["payload_sha256"] = case["edit_sha256"] = editdoc.payload_sha256(version["payload"])
    with pytest.raises(ValueError, match="Unsupported cue text"):
        prepare(**case)


@pytest.mark.parametrize("cut", [False, True])
def test_stop_before_upstream_silently_trims_or_drops_a_scene(cut):
    case = control(compact=cut)
    # Long transcript and audio, short picture. Keep the requested plan intact.
    case["video_end_us"] = 13_500_000
    with pytest.raises(ValueError, match="video stream"):
        prepare(**case)
    case["video_end_us"] = 15_000_000
    assert prepare(**case)[0]["plan"]["clips"][0]["scenes"][-1]["end"] == 15
