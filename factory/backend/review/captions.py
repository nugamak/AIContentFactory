"""Versioned plain captions: one pinned font and optional word corrections on the bound transcript."""
from __future__ import annotations

import hashlib
import os
import re
from dataclasses import replace
from pathlib import Path

from factory.backend.core.ids import canonical_json, hash_payload
from factory.backend.review.sidecar import serialize
from factory.backend.review.pause_cuts import Timeline
from factory.backend.selection.transcript_view import TranscriptView, Word, sanitize_label

# https://github.com/rsms/inter/releases/tag/v4.1 — extras/ttf/Inter-Regular.ttf, SIL OFL 1.1.
FONT_FILE = Path(__file__).parent / "fonts" / "inter-4.1" / "Inter-Regular.ttf"
FONT_SHA256 = "40d692fce188e4471e2b3cba937be967878f631ad3ebbbdcd587687c7ebe0c82"
PRESET = "captions/default@1"
RENDER_ALGO = "s2.approval.render/2"
STYLE = {"id": PRESET, "family": "Inter", "face": "Inter-Regular", "font_sha256": FONT_SHA256,
         "size": 68, "primary": "&H00FFFFFF", "outline_color": "&H00000000", "outline": 3,
         "alignment": 2, "margin_x": 80, "margin_y": 180}


def enabled(words: int) -> dict:
    return {"enabled": True, "style": {**STYLE, "max_words_per_line": words}}


def resolve(ref: str, snapshot: dict) -> dict:
    """A known legacy preset or an integrity-bound F1 preference snapshot; called only on off -> on."""
    if ref == PRESET and snapshot.get("caption_preset_ref") == ref:
        return enabled(4)
    prefs = snapshot.get("caption_preferences")
    if isinstance(prefs, dict) and type(prefs.get("schema")) is int and prefs["schema"] == 1:
        data = prefs.get("payload")
        if (isinstance(data, dict) and ref == snapshot.get("caption_preset_ref") == prefs.get("sha256")
                == hash_payload(data) and data.get("font") == "Inter"):
            subs = data.get("subtitles")
            if isinstance(subs, dict) and subs.get("style") == "default":
                count = subs.get("max_words_per_line")
                if type(count) is int and 1 <= count <= 12:
                    return enabled(count)
    raise ValueError("The run does not name a supported caption preset.")


def valid_overrides(value: object) -> bool:
    """Canonical decimal keys are absolute word indices in this version's bound transcript."""
    return isinstance(value, dict) and all(
        isinstance(key, str) and re.fullmatch(r"0|[1-9][0-9]{0,9}", key)
        and isinstance(text, str) and 1 <= len(text) <= 128
        and not any(ch.isspace() for ch in text) and sanitize_label(text, 128) == text
        for key, text in value.items()
    )


def valid(value: object) -> bool:
    if not isinstance(value, dict) or not isinstance(value.get("style"), dict):
        return False
    count = value["style"].get("max_words_per_line")
    if type(count) is not int or not 1 <= count <= 12:
        return False
    canonical = enabled(count)
    if "overrides" in value:
        edits = value["overrides"]
        if not edits or not valid_overrides(edits):
            return False
        canonical["overrides"] = edits
    return canonical_json(value) == canonical_json(canonical)


def _time(cs: int) -> str:
    return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"


def _literal(text: str) -> str:
    # ASS interprets backslash-N/n/h and brace override blocks. A word joiner keeps a literal
    # backslash visible without starting an escape. Escape braces only after treating backslashes.
    return sanitize_label(text, len(text)).replace("\\", "\\\u2060").replace("{", "\\{").replace("}", "\\}")


def document(style: dict, view: TranscriptView, rng: dict, overrides: dict[str, str] | None = None,
             *, timeline: Timeline = Timeline(())) -> str:
    """Restrict to the edit's word indices and source interval; timestamps in the ASS file are clip-relative."""
    header = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n"
        "[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,"
        "Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,"
        "MarginL,MarginR,MarginV,Encoding\n"
        f"Style: Default,{style['family']},{style['size']},{style['primary']},{style['primary']},"
        f"{style['outline_color']},{style['outline_color']},0,0,0,0,100,100,0,0,1,{style['outline']},0,"
        f"{style['alignment']},{style['margin_x']},{style['margin_x']},{style['margin_y']},1\n"
        "[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n"
    )
    lines = []
    for begin, finish, words in _timed_lines(style, view, rng, overrides, timeline):
        text = " ".join(_literal(word.text) for word in words)
        lines.append(f"Dialogue: 0,{_time(begin)},{_time(finish)},Default,,0,0,0,,{text}\n")
    return header + "".join(lines)


def _timed_lines(style: dict, view: TranscriptView, rng: dict, overrides: dict[str, str] | None,
                 timeline: Timeline) -> list[tuple[int, int, list[Word]]]:
    """Group corrected words on the plain caption renderer's centisecond clock."""
    if not 0 <= rng["first_word"] <= rng["last_word"] < len(view.words):
        raise ValueError("caption word range outside the bound transcript")
    start, end = rng["start_us"], rng["end_us"]
    cues = []
    group = []
    for index in range(rng["first_word"], rng["last_word"] + 1):
        word = view.words[index]
        if word.end_us <= start or word.start_us >= end or not word.text.strip():
            continue
        if group and (len(group) == style["max_words_per_line"] or word.seg != group[-1].seg
                      or word.start_us - group[-1].end_us >= 500_000):
            cues.append(group)
            group = []
        if overrides and str(index) in overrides:
            word = replace(word, text=overrides[str(index)])
        group.append(word)
    if group:
        cues.append(group)
    lines = []
    for i, words in enumerate(cues):
        begin = timeline.relative_us(max(0, words[0].start_us - start)) // 10_000
        stop = min(end, max(word.end_us for word in words))
        finish = (timeline.relative_us(stop - start) + 9_999) // 10_000
        if i + 1 < len(cues):
            finish = min(finish, timeline.relative_us(max(0, cues[i + 1][0].start_us - start)) // 10_000)
        if finish > begin:
            lines.append((begin, finish, words))
    if not lines:
        raise ValueError("no timed caption text inside the clip")
    return lines


def subrip(frozen: dict, view: TranscriptView, rng: dict, *, timeline: Timeline = Timeline(())) -> str:
    limit_ms = timeline.relative_us(rng["end_us"] - rng["start_us"]) // 1000
    cues = []
    for begin, finish, words in _timed_lines(frozen["style"], view, rng, frozen.get("overrides"), timeline):
        start, end = 10 * begin, min(10 * finish, limit_ms)
        text = " ".join(sanitize_label(word.text, len(word.text)) for word in words).strip()
        if start < end and text:
            cues.append((start, end, text))
    if not cues:
        raise ValueError("no timed caption text inside the clip")
    return serialize(cues, "srt")


def _windows_short_name(directory: Path) -> Path | None:
    import ctypes
    from ctypes import wintypes

    lookup = ctypes.WinDLL("kernel32", use_last_error=True).GetShortPathNameW
    lookup.argtypes = (wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD)
    lookup.restype = wintypes.DWORD
    buffer = ctypes.create_unicode_buffer(32768)
    length = lookup(str(directory), buffer, len(buffer))
    return Path(buffer.value) if 0 < length < len(buffer) else None


def font_workdir(directory: Path, relative_font: str) -> Path | None:
    """Return a path to the same attempt that legacy Windows font readers can open."""
    def fits(base: Path) -> bool:
        return len(str(base / relative_font).encode("utf-16-le")) < 260 * 2

    if os.name != "nt" or fits(directory):
        return directory
    alias = _windows_short_name(directory)
    if alias is not None and fits(alias):
        try:
            if alias.samefile(directory):
                return alias
        except OSError:
            pass
    return None


def libass_workdir(directory: Path) -> Path:
    # Review also verifies the face selected by libass after the render.
    return font_workdir(directory, "fonts/" + FONT_FILE.name) or directory


def stage_files(directory: Path, style: dict, view: TranscriptView, rng: dict,
                overrides: dict[str, str] | None = None, *, timeline: Timeline = Timeline(())) -> None:
    # Hash and pass the very same bytes into this attempt's private fontsdir.
    data = FONT_FILE.read_bytes()
    if hashlib.sha256(data).hexdigest() != style["font_sha256"]:
        raise ValueError("the bundled caption font failed its SHA-256 check")
    script = document(style, view, rng, overrides, timeline=timeline)
    fonts = directory / "fonts"
    fonts.mkdir()
    (fonts / "Inter-Regular.ttf").write_bytes(data)
    (directory / "captions.ass").write_text(script, encoding="utf-8-sig", newline="\n")


def selected_face(stderr: str) -> bool:
    """A fallback, unreadable font, absent selection or different face must not produce an approvable master."""
    # FFmpeg progress ends with CR; a libass record can start immediately after it.
    stderr = stderr.replace("\r", "\n")
    events = re.findall(r"^\[Parsed_ass_\d+ @ (?:0x)?[0-9a-fA-F]+\] (.*)$", stderr, re.MULTILINE)
    loaded = any(event.strip().replace("\\", "/") == "Loading font file 'fonts/Inter-Regular.ttf'" for event in events)
    selections = [event.rsplit(", ", 1)[-1].strip() for event in events if event.startswith("fontselect:")]
    return (loaded and bool(selections) and all(face == "Inter-Regular" for face in selections)
            and not re.search(r"glyph 0x|failed to find|selecting one more font|error opening memory font",
                              stderr, re.IGNORECASE))
