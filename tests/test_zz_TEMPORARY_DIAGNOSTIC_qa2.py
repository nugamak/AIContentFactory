"""TEMPORARY / DIAGNOSTIC — NOT TO BE MERGED (PR #24, ChatGPT-approved single diagnostic run).

Why does the XOR-corrupted fixture of tests/test_pipeline_quality.py stay decodable on Ubuntu's FFmpeg 6.1.1? This test
asserts nothing; it prints the corruption range, the MP4 box map, the packets that overlap the mutated bytes, and the
exact s1.qa/2 decode's return code and stderr, straight to the CI log. Remove this file before merge."""

from __future__ import annotations

import json
import struct

from test_pipeline_quality import media  # noqa: F401  (fixture: the exact fixture files)

from factory.backend.core import ffmpeg as ff
from factory.backend.pipeline import quality as qa
from factory.backend.settings import Settings

RANGE = 4000                              # the fixture XORs data[len // 3 : len // 3 + 4000] with 0x55


def _boxes(data: bytes) -> list[tuple[str, int, int]]:
    """Top-level MP4 boxes as (type, start, end)."""
    out, pos = [], 0
    while pos + 8 <= len(data):
        size, kind = struct.unpack(">I4s", data[pos:pos + 8])
        if size == 1 and pos + 16 <= len(data):
            size = struct.unpack(">Q", data[pos + 8:pos + 16])[0]
        if size < 8:
            out.append((kind.decode("latin-1"), pos, len(data)))
            break
        out.append((kind.decode("latin-1"), pos, pos + size))
        pos += size
    return out


def test_TEMPORARY_DIAGNOSTIC_why_the_corrupt_fixture_decodes(media, capsys):  # noqa: N802
    tools = ff.locate(Settings().ffmpeg_candidates())
    good, corrupt = media["corrupt"].with_name("good.mp4"), media["corrupt"]
    original, mutated = good.read_bytes(), corrupt.read_bytes()
    start, end = len(original) // 3, len(original) // 3 + RANGE
    changed = [i for i, (a, b) in enumerate(zip(original, mutated, strict=True)) if a != b]
    lines = ["", "=" * 30 + " TEMPORARY DIAGNOSTIC (PR #24, s1.qa/2) " + "=" * 30,
             ff.version(tools)[0],
             f"A. file size {len(mutated)}; XOR range [{start}, {end}) (end exclusive); "
             f"bytes actually changed: first {changed[0] if changed else None}, last {changed[-1] if changed else None}, "
             f"count {len(changed)}"]
    lines.append("   top-level boxes (type, start, end): " + json.dumps(_boxes(mutated)))
    lines.append("   boxes overlapping the range: " + json.dumps(
        [b for b in _boxes(mutated) if b[1] < end and b[2] > start]))
    streams = json.loads(ff.run(tools.ffprobe, ["-v", "error", "-print_format", "json", "-show_streams",
                                                str(corrupt)]).stdout or "{}").get("streams", [])
    kinds = {s.get("index"): f"{s.get('codec_type')}/{s.get('codec_name')}" for s in streams}
    lines.append("   streams: " + json.dumps(kinds))
    probe = ff.run(tools.ffprobe, ["-v", "error", "-print_format", "json", "-show_entries",
                                   "packet=stream_index,pos,size,flags,pts,dts", "-show_packets", str(corrupt)])
    packets = json.loads(probe.stdout or "{}").get("packets", [])
    overlap = [p for p in packets if p.get("pos") not in (None, "N/A")
               and int(p["pos"]) < end and int(p["pos"]) + int(p["size"]) > start]
    lines.append(f"B. ffprobe -show_packets rc={probe.returncode}, {len(packets)} packets, stderr={probe.stderr!r}")
    for p in overlap:
        p0, p1 = int(p["pos"]), int(p["pos"]) + int(p["size"])
        lines.append(f"   OVERLAP stream {p['stream_index']} ({kinds.get(p['stream_index'])}) pos={p0} size={p['size']} "
                     f"end={p1} flags={p.get('flags')} pts={p.get('pts')} dts={p.get('dts')} "
                     f"mutated bytes in packet={max(0, min(end, p1) - max(start, p0))}")
    if not overlap:
        lines.append("   OVERLAP none: no packet intersects the mutated range")
    decode = qa.decode_args(corrupt, video=True, audio=True)
    result = ff.run(tools.ffmpeg, decode, timeout=120)
    lines.append("C. exact s1.qa/2 decode argv: " + json.dumps(decode))
    lines.append(f"   rc={result.returncode}")
    lines.append("   stderr (complete):")
    lines += ["   | " + line for line in result.stderr.splitlines()]
    verbose = ff.run(tools.ffmpeg, ["-hide_banner", "-nostdin", "-nostats", "-v", "verbose", "-err_detect",
                                    "bitstream+buffer+explode", "-i", str(corrupt), "-map", "0", "-f", "null", "-"],
                     timeout=120)
    lines.append(f"D. verbose decode (diagnostic only) rc={verbose.returncode}; lines naming an error / corrupt / conceal:")
    lines += ["   | " + line for line in verbose.stderr.splitlines()
              if any(w in line.lower() for w in ("error", "corrupt", "conceal", "invalid", "missing", "overread"))]
    frames = ff.run(tools.ffprobe, ["-v", "warning", "-err_detect", "bitstream+buffer+explode", "-print_format", "json",
                                    "-count_frames", "-show_entries", "stream=index,nb_read_frames,nb_read_packets",
                                    str(corrupt)], timeout=120)
    lines.append(f"   ffprobe -count_frames rc={frames.returncode} stdout={frames.stdout.strip()!r} "
                 f"stderr={frames.stderr.strip()!r}")
    lines.append("=" * 100)
    with capsys.disabled():
        print("\n".join(lines), flush=True)
