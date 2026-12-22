"""Seekable read-only preview of simple, verified Factory MP4 masters.

Hide one sound track descriptor in transit. All payload bytes, including sound,
are still present. This is a playback aid only. Never use as an export or redaction.
"""
from pathlib import Path
from typing import BinaryIO

from starlette.datastructures import Headers
from starlette.responses import FileResponse, Response
from starlette.types import Message, Receive, Scope, Send


def _boxes(stream: BinaryIO, start: int, end: int):
    # Fixed-depth walk, at most 32 siblings per level. Skip mdat and sample
    # tables by offset. Reject extended/implicit sizes and malformed children.
    for _ in range(32):
        if start == end:
            return
        stream.seek(start)
        header = stream.read(8)
        size = int.from_bytes(header[:4], "big")
        if len(header) != 8 or size < 8 or start + size > end:
            raise ValueError
        yield header[4:], start, start + size
        start += size
    if start != end:
        raise ValueError


def _sound_offset(path: Path) -> int:
    with path.open("rb") as stream:
        roots = list(_boxes(stream, 0, stream.seek(0, 2)))
        if [kind for kind, _, _ in roots if kind != b"free"] not in (
            [b"ftyp", b"moov", b"mdat"], [b"ftyp", b"mdat", b"moov"],
        ):
            raise ValueError
        (_, start, end), = (box for box in roots if box[0] == b"moov")
        movie = list(_boxes(stream, start + 8, end))
        tracks = [box for box in movie if box[0] == b"trak"]
        if len(tracks) != 2 or any(k == b"mvex" for k, _, _ in movie):
            raise ValueError
        handlers = {}
        for _, track, end in tracks:
            (_, mdia, stop), = (b for b in _boxes(stream, track + 8, end) if b[0] == b"mdia")
            (_, hdlr, stop), = (b for b in _boxes(stream, mdia + 8, stop) if b[0] == b"hdlr")
            if hdlr + 20 > stop:
                raise ValueError
            stream.seek(hdlr + 16)
            handlers[stream.read(4)] = track + 4
        if handlers.keys() != {b"vide", b"soun"}:
            raise ValueError
        return handlers[b"soun"]


class SilentPreview(FileResponse):
    """Reuse the original single-range reader and preserve all sample offsets."""

    def __init__(self, path: Path, sha: str):
        self.offset = _sound_offset(path)
        super().__init__(path, media_type="video/mp4", headers={
            "Cache-Control": "private, no-store", "ETag": f'"silent-v1-{sha}"',
        })

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        ranges = Headers(scope=scope).getlist("range")
        if len(ranges) > 1 or any("," in r for r in ranges):
            return await Response(status_code=400)(scope, receive, send)
        position = 0
        active = False

        async def project(message: Message) -> None:
            nonlocal position, active
            if message["type"] == "http.response.start":
                active = message["status"] in (200, 206)
                if message["status"] == 206:
                    selected = Headers(raw=message["headers"])["content-range"]
                    position = int(selected.split()[1].split("-")[0])
            if active and message["type"] == "http.response.body":
                chunk = message["body"]
                start = max(position, self.offset)
                end = min(position + len(chunk), self.offset + 4)
                if start < end:
                    patch = b"free"[start - self.offset:end - self.offset]
                    message["body"] = chunk[:start - position] + patch + chunk[end - position:]
                position += len(chunk)
            await send(message)

        # A server-side sendfile shortcut would bypass the projection.
        await super().__call__({**scope, "extensions": {}}, receive, project)
