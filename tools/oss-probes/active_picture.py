"""An offline FFmpeg filter for known unpadded SDR plates, before compositing.

The caller supplies the approved active picture at its fitted size. Never
infer a crop, accept a shell expression or replace an existing Daily master.
"""
from typing import NamedTuple

COLOR = "in_color_matrix=bt709:out_color_matrix=bt709:in_range=limited:out_range=limited"


class Layout(NamedTuple):
    width: int
    height: int
    x: int
    y: int


def placement(width: int, height: int, factor: int) -> Layout:
    """Preserve the 480x854 yuv420p grid, including asymmetric black borders."""
    if type(factor) is not int or factor not in (2, 4):
        raise ValueError("only the qualified 2x and 4x profiles")
    if any(type(n) is not int or n < 2 or n % 2 for n in (width, height)):
        raise ValueError("expected positive even plate dimensions")
    if width > 480 or height > 854 or (width != 480 and height != 854):
        raise ValueError("expected a fitted plate with one flush axis")
    # FFmpeg's 4:2:0 pad rounds the unscaled origin down to a chroma boundary.
    x, y = ((480 - width) // 4) * 2, ((854 - height) // 4) * 2
    return Layout(width * factor, height * factor, x * factor, y * factor)


def picture_filter(width: int, height: int, factor: int) -> str:
    """For square-pixel yuv420p, limited BT.709, no external layers."""
    w, h, x, y = placement(width, height, factor)
    scale = f"scale={w}:{h}:flags=lanczos:{COLOR}"
    if (width, height) != (480, 854):
        scale += f",pad={480*factor}:{854*factor}:{x}:{y}:color=black"
    return scale


def project_1080(rect: Layout) -> Layout:
    """Map both saved luma edges from a 480x854 canvas, without recentring.

    Only a full-width square-pixel 4:2:0 source rectangle is qualified here.
    The input is the clean plate, with no burnt-in overlays or inferred crop.
    """
    if (not isinstance(rect, Layout) or any(type(n) is not int or n % 2 for n in rect)
            or rect.x != 0 or rect.width != 480 or rect.height < 2
            or rect.y < 0 or rect.y + rect.height > 854):
        raise ValueError("expected an explicit full-width 4:2:0 rectangle inside 480x854")

    def edge(y: int) -> int:
        return (y * 1920 + 427) // 854

    top = edge(rect.y)
    return Layout(1080, edge(rect.y + rect.height) - top, 0, top)


def anchored_1080_filter(rect: Layout) -> str:
    """Fit a known clean plate at its projected coordinates before captions."""
    w, h, x, y = project_1080(rect)
    # 4:2:0 pad snaps an odd y down. Keep full vertical chroma resolution
    # until positioning is complete, then return to the delivery format.
    fmt = "yuv422p" if (y | h) & 1 else "yuv420p"
    graph = f"scale={w}:{h}:flags=bicubic:{COLOR},format={fmt}"
    if h != 1920:
        graph += f",pad=1080:1920:{x}:{y}:color=black"
    if fmt == "yuv422p":
        # Area sampling shares the one mixed chroma row without ringing into the matte.
        graph += f",scale=iw:ih:flags=area:{COLOR},format=yuv420p"
    return graph + ",setsar=1"
