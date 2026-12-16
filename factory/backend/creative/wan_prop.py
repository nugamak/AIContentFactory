"""Single owned fictional prop for the managed local desktop cycle only."""

from contextlib import contextmanager
import re
import struct
import zlib

from sqlalchemy import select

from factory.backend.core.ids import sha256_hex
from factory.backend.creative import river_motion
from factory.backend.creative.models import CreativeReference, CreativeVersion
from factory.backend.review.service import ReviewError


def _still(data):
    """Bound the decoder input and exclude animations, palettes and embedded profiles."""
    if not data or len(data) > 4 * 1024 * 1024 or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return False
    offset = 8
    has_pixels = False
    while offset + 12 <= len(data):
        length, tag = struct.unpack_from(">I4s", data, offset)
        end = offset + 8 + length
        if end + 4 > len(data) or zlib.crc32(data[offset + 4:end]) != struct.unpack_from(">I", data, end)[0]:
            return False
        if offset == 8:
            if tag != b"IHDR" or length != 13:
                return False
            w, h, depth, color, compression, filtering, interlace = struct.unpack_from(">IIBBBBB", data, offset + 8)
            if (not 1 <= w <= 2048 or not 1 <= h <= 2048 or depth != 8 or color not in (2, 6)
                    or compression or filtering or interlace):
                return False
        elif tag == b"IEND":
            return has_pixels and not length and end + 4 == len(data)
        elif tag == b"IDAT":
            has_pixels |= length > 0
        elif tag not in (b"sRGB", b"pHYs", b"gAMA", b"cHRM"):
            return False
        offset = end + 4
    return False


def image(conn, account, ref):
    """Recheck the current rights as well as the frozen binding. No cross-account fallback."""
    digest = ref["digest"]
    if (ref["media"] != "image" or ref["rights"] != "OWN" or ref["role"] != "prop"
            or ref.get("depicts_real_person") or ref.get("exclusions") or not ref["evidence"].strip()
            or not re.fullmatch(r"[a-f0-9]{64}", digest)):
        return None
    current = conn.scalar(select(CreativeVersion.payload).where(
        CreativeVersion.account_id == account, CreativeVersion.document_id == ref["character_id"],
        CreativeVersion.kind == "character").order_by(CreativeVersion.version.desc()).limit(1))
    stored = {k: v for k, v in ref.items() if k not in ("character_id", "character_version")}
    if not current or current["person"] != "fictional" or stored not in current["references"]:
        return None
    data = conn.scalar(select(CreativeReference.data).where(
        CreativeReference.account_id == account, CreativeReference.digest == digest,
        CreativeReference.media_type == "image/png"))
    if data and sha256_hex(data) == digest and _still(data):
        return data
    return None


def condition(request, ref, action):
    """Use the VACE reference slot, then remove the reference latent before decoding."""
    name = ref["digest"]
    graph = request["prompt"]
    request["extra_data"]["factory_shot"]["prop_sha256"] = name
    graph["4"]["inputs"]["text"] = action
    graph["5"]["inputs"]["text"] = "text, captions, logos, people, faces, duplicate objects, flicker, cuts, morphing"
    graph["12"] = {"class_type": "LoadImage", "inputs": {"image": name + ".png"}}
    graph["6"]["inputs"]["reference_image"] = ["12", 0]
    graph["13"] = {"class_type": "TrimVideoLatent", "inputs": {"samples": ["8", 0], "trim_amount": ["6", 3]}}
    graph["9"]["inputs"]["samples"] = ["13", 0]


@contextmanager
def stage(ctx, data):
    if data is None:
        yield
        return
    if not ctx.settings.desktop_cycle_sha or sha256_hex(data) != ctx.payload.get("prop_sha256"):
        raise ReviewError("CUT_PACKET_STALE", "Check the local object reference.")
    workspace = ctx.attempt_dir / "wan" / "input"
    workspace.mkdir(parents=True, exist_ok=True)
    file = workspace / (sha256_hex(data) + ".png")
    with file.open("xb") as stream:
        stream.write(data)
    try:
        with river_motion.stage(ctx, workspace, file) as digest:
            yield digest
    finally:
        file.unlink(missing_ok=True)
