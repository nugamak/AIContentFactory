"""The framing filter graphs of the S1 preview and the S2 approval master (DECISIONS S1.4-FRAMING, S2.2-SHARED).

One fixed graph per frozen policy. Pixels are made square first (display width = coded width x SAR); CENTER covers the
frame and crops, FIT_BLUR fits the picture over a blurred cover of itself. Only numbers and fixed option names enter a
graph. ``convert`` adds swscale colour options to that first scale and ``tag`` a last filter that labels the frames (the
S2 SDR path, S2.2-COLOR); S1 passes neither, so its graphs stay byte-for-byte the S1.4 ones. Each caller's algorithm
identity (``s1.preview/1``, ``s2.approval.render/1``) names its own graphs: a change here is a new identity for every
caller whose graph changes.
"""

from __future__ import annotations

POLICIES = ("CENTER", "FIT_BLUR")


def graphs(width: int, height: int, fps: int, blur: str, *, convert: str | None = None,
           tag: str | None = None) -> dict[str, str]:
    """{policy: graph} for a ``width`` x ``height`` output at ``fps``, the FIT_BLUR background blurred by ``blur``."""
    square = "scale='trunc(iw*sar/2)*2':ih" + (f":{convert}" if convert else "") + ",setsar=1"
    cover = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}"
    fit = f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2"
    out = f"setsar=1,fps={fps},format=yuv420p" + (f",{tag}" if tag else "")
    return {
        "CENTER": f"{square},{cover},{out}",
        "FIT_BLUR": f"{square},split=2[bg][fg];[bg]{cover},{blur}[b];[fg]{fit}[f];[b][f]overlay=(W-w)/2:(H-h)/2,{out}",
    }
