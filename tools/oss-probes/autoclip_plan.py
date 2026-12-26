"""Offline AutoClip 1.8.0 input projection. Never imports an external app or starts a job.

Caller supplies a trusted, already account-scoped edit and the observed identities
of its two local inputs. This does not grant access or accept a rendered master.
Only a source plan and SOURCE-clock SRT are produced. No style installation.
"""
import io
from html import escape
import json
import zipfile
from fractions import Fraction
from hashlib import sha256

from factory.backend.review import captions, editdoc, pause_cuts, sidecar
from factory.backend.selection.transcript_view import TranscriptView, sanitize_label


def control_pack() -> bytes:
    """Original, data-only style pack for the pinned schema test. No media or font binaries."""
    manifest = {
        "format": "autoclip-style-pack", "format_version": 1, "template_id": "kd_control",
        "name_en": "KadrDeck control", "name_zh": "测试卡",
        "fonts": [{"family": "Inter", "weight": 400, "fallback": "sans"}],
        "style_document": {
            "schema_version": 2,
            "settings": {"name_en": "KadrDeck control", "layers": [{"role": "title", "y": 0.2, "size": 68}]},
            "caption": {"font": {"family": "Inter", "size_px": 68, "weight": 400},
                        "motion": {"entry": "none"}, "geometry": {"max_rows": 1}},
        },
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        info = zipfile.ZipInfo("style-pack.json", (2026, 1, 1, 0, 0, 0))
        info.create_system = 0
        archive.writestr(info, json.dumps(manifest, sort_keys=True, ensure_ascii=False).encode())
    return out.getvalue()


def _source_srt(doc: dict, view: TranscriptView) -> str:
    # Preserve the renderer's groups, corrections and source clock. Inward
    # millisecond bounds prevent centisecond rounding leaking out of the edit.
    r, frozen = doc["range"], doc["captions"]
    source_range = {**r, "start_us": 0, "end_us": view.duration_us}
    lines = captions._timed_lines(frozen["style"], view, source_range, frozen.get("overrides"),
                                  pause_cuts.Timeline(()))
    cues = []
    if sum(len(group) for _, _, group in lines) != r["last_word"] - r["first_word"] + 1:
        raise ValueError("Missing selected words")
    for start_cs, end_cs, words in lines:
        left = max(10 * start_cs, (r["start_us"] + 999) // 1000)
        right = min(10 * end_cs, r["end_us"] // 1000)
        text = " ".join(sanitize_label(w.text, len(w.text)) for w in words).strip()
        if not text or len(escape(text, quote=False)) > 160:
            raise ValueError("Unsupported cue text")
        if right - left < 50 or left >= 360_000_000 or right >= 360_000_000:
            raise ValueError("Unsupported cue timing")
        cues.append((left, right, text))
    return sidecar.serialize(cues, "srt")


def _spans(doc: dict) -> list[dict]:
    r = doc["range"]
    origin = Fraction(r["start_us"], 1_000_000)
    cursor = origin
    spans = []
    for left, right in editdoc.timeline(doc).cuts:
        spans.append((cursor, origin + Fraction(left, pause_cuts.FPS)))
        cursor = origin + Fraction(right, pause_cuts.FPS)
    spans.append((cursor, Fraction(r["end_us"], 1_000_000)))
    if len(spans) > 30 or any(b - a < Fraction(1, 2) or float(b) - float(a) < .5 for a, b in spans):
        raise ValueError("Unrepresentable AutoClip scene count or length")
    return [{"start": float(a), "end": float(b), "label": "control"} for a, b in spans]


def prepare(*, version: dict, account_id: str, item_id: str, edit_id: str, edit_sha256: str,
            source: dict, transcript: dict, view: TranscriptView, video_end_us: int) -> tuple[dict, str]:
    """Preview-only recipe for an approved local input, no side effects or paths."""
    doc = editdoc.validate_payload(version["payload"])
    identity = version["account_id"], version["content_item_id"], version["id"], version["payload_sha256"]
    if (identity != (account_id, item_id, edit_id, edit_sha256)
            or editdoc.payload_sha256(doc) != edit_sha256
            or source != doc["source"] or transcript != doc["transcript"]
            or view.transcript_sha256 != transcript["sha256"]):
        raise ValueError("Wrong scope, version or input")
    if not doc["captions"]["enabled"] or "openedit" in doc or doc["framing"]["policy"] != "CENTER":
        raise ValueError("Only plain captioned CENTER controls are mapped")
    r = doc["range"]
    # For this control, video starts at zero. Use the probed end of the video
    # stream, never the longer audio, container or transcript duration.
    if type(video_end_us) is not int or r["end_us"] > video_end_us:
        raise ValueError("Selected scenes exceed the verified video stream")
    if r["end_us"] > view.duration_us or r["last_word"] >= len(view.words):
        raise ValueError("Range exceeds the transcript")
    if "pause_cuts" in doc and editdoc.timeline(doc) != pause_cuts.plan(view, r["start_us"], r["end_us"]):
        raise ValueError("Unverified pause mapping")
    spans = _spans(doc)
    if editdoc.timeline(doc).relative_us(r["end_us"] - r["start_us"]) > 1_800_000_000:
        raise ValueError("Exceeds upstream duration limit")
    # Keep only the selected words on the full source clock. No second retime.
    if any(w.start_us < r["start_us"] or w.end_us > r["end_us"]
           for w in view.words[r["first_word"]:r["last_word"] + 1]):
        raise ValueError("Partial words require review")
    srt = _source_srt(doc, view)
    if not srt.strip() or len(srt.encode()) > 4 * 1024 * 1024:
        raise ValueError("Unusable source captions")
    # Keep the binding separate from ExternalRenderPlan. This fixture's template
    # ID is for schema checks only. The caller must not install or fetch it.
    return {
        "binding": {"account_id": account_id, "item_id": item_id, "edit_id": edit_id,
                    "edit_sha256": edit_sha256, "source": doc["source"], "transcript": doc["transcript"],
                    "style_zip_sha256": sha256(control_pack()).hexdigest(),
                    "video_end_us": video_end_us, "clock": "SOURCE", "srt_sha256": sha256(srt.encode()).hexdigest()},
        "prepare": {"transcribe": False, "extract_keyframes": False},
        "export_kits": False,
        "plan": {"clips": [{"title": "Independent control", "id": edit_id, "scenes": spans}],
                 "platforms": ["youtube_shorts"], "template": "kd_control", "subtitles": True,
                 "brand_outro": False, "portrait_layout": "crop"},
    }, srt


def verify_srt(binding: dict, data: bytes) -> None:
    if binding["clock"] != "SOURCE" or sha256(data).hexdigest() != binding["srt_sha256"]:
        raise ValueError("Wrong sidecar for this source plan")
