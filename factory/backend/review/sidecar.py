"""Serialize plain timed text. SubRip formatting adapted from OpenScene (see OpenScene-MIT.txt)."""
from collections.abc import Iterable
from html import escape
from typing import Literal


def serialize(cues: Iterable[tuple[int, int, str]], format: Literal["srt", "vtt"]) -> str:
    """Write numbered SubRip or WebVTT using clip-relative integer milliseconds."""
    separator = "," if format == "srt" else "."

    def timestamp(milliseconds: int) -> str:
        seconds, ms = divmod(milliseconds, 1000)
        minutes, seconds = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        return f"{hours:02}:{minutes:02}:{seconds:02}{separator}{ms:03}"

    blocks = []
    for index, (start, end, text) in enumerate(cues, 1):
        prefix = f"{index}\n" if format == "srt" else ""
        blocks.append(f"{prefix}{timestamp(start)} --> {timestamp(end)}\n{escape(text, quote=False)}")
    header = "WEBVTT\n\n" if format == "vtt" else ""
    return header + "\n\n".join(blocks) + "\n"
