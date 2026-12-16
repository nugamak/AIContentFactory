"""Versioned staging for one origami boat on water. The source supplies the banks,
water palette, fold proportions and hull colour. Only local VACE sees these frames.
"""

from contextlib import contextmanager
from math import ceil, cos, pi, sin
from random import Random
import re
from statistics import median
import struct
import zlib

from factory.backend.core import ffmpeg
from factory.backend.core.ids import hash_payload, sha256_hex
from factory.backend.jobs.retry import PermanentJobError
from factory.backend.workers.context import ResourceUnavailable

RECIPE = "paper-current/2"
W, H, COUNT = 288, 512, 25


def route(goal, shots):
    """Compile the whole edit at once so the following shot inherits the exit point."""
    if len(shots) != 3 or not re.search(r"кораблик|лодочк|paper boat|origami boat", goal, re.I):
        return None
    moves = []
    x, y = 0.5, 0.63
    for i, shot in enumerate(shots):
        location, cue = shot["scene"].lower(), shot["action"].lower()
        if not re.search(r"руч(е|ь)|рек[аеуи]|вод[аыеу]|stream|river|water|creek", location):
            return None
        left = bool(re.search(r"влево|налево|справа|от правого|to the left|from (the )?right", cue))
        right = bool(re.search(r"вправо|направо|слева|от левого|to the right|from (the )?left", cue))
        away = bool(re.search(r"меньше|удаля|вдаль|к горизонту|вдалек|away|reced|smaller", cue))
        near = bool(re.search(r"приближа|к камере|навстречу|towards? (the )?camera|approach", cue))
        if (left and right) or (away and near) or not (left or right or away or near):
            return None
        close = bool(re.search(r"крупн|ближе|close.up|closer", cue))
        direction = int(right) - int(left)
        if i == 0:
            x -= direction * .22
        dx = direction * (.13 if close else .20)
        dy = -.14 if away else .095 if near else -.045
        end_x = max(.32, min(.68, x + dx)) if direction else (x + .48) * .5
        end_y = max(.395, min(.7, y + dy))
        if (direction and (end_x - x) * direction < .04) or abs(end_y - y) < .02:
            return None
        # The close shot changes focal length while preserving the waterline and screen direction.
        focal = 1.33 if close else 1.0
        def pose(px, py):
            half = min((py - .21) * .66 * focal, px - .045, .955 - px, .335)
            return [round(v * dim) for v, dim in zip((px, py, half), (W, H, W))]
        moves.append({"from": pose(x, y), "to": pose(end_x, end_y), "shot": i + 1,
                      "direction": direction, "close": close})
        x, y = end_x, end_y
    return moves


def bind(request, move):
    info = request["extra_data"]["factory_shot"]
    info["motion"] = {"recipe": RECIPE, "move": move}
    graph = request["prompt"]
    graph["14"] = {"class_type": "LoadImage", "inputs": {"image": hash_payload(info) + ".png"}}
    graph["6"]["inputs"].update(control_video=["14", 0], control_masks=["14", 1])
    graph["4"]["inputs"]["text"] = (
        "One folded red paper boat with a low pointed hull and a single white triangular centre fold. "
        "It floats upright on a sunlit stream. Natural ripples, soft reflections, stable banks. "
        "Continuous motion, the same object and surroundings. " + graph["4"]["inputs"]["text"])
    graph["5"]["inputs"]["text"] += ", animals, eyes, ducks, birds, second boat, cropped bow"


def _sample(rgb):
    """Require a centred vermilion hull and bright fold above it, on blue-green water."""
    rows = [rgb[y*W*3:(y+1)*W*3] for y in range(H)]
    hull, fold, water = [], [], {}
    for y, row in enumerate(rows):
        if y < H // 4:
            continue
        band = []
        for x in range(W):
            r, g, b = row[3*x:3*x+3]
            if r > 160 and r > 2*g and b < 52:
                hull.append((x, y, r, g, b))
            if r > 237 and g > 213 and b > 155:
                fold.append((x, y))
            if g > r + 26 and b > r + 25 and abs(g-b) < 52:
                band.append((r, g, b))
        if len(band) > 16:
            water[y] = tuple(int(median(c)) for c in zip(*band))
    if len(hull) < 500 or len(water) < H // 4:
        return None
    # Water can mirror the red paper. Keep the dense connected band above the first gap.
    counts = [0]*H
    for _, y, *_ in hull:
        counts[y] += 1
    peak = counts.index(max(counts))
    lo = hi = peak
    while lo > 0 and counts[lo-1] >= 10:
        lo -= 1
    while hi < H-1 and counts[hi+1] >= 10:
        hi += 1
    hull = [h for h in hull if lo <= h[1] <= hi]
    if len(hull) < 500:
        return None
    left, right = min(h[0] for h in hull), max(h[0] for h in hull)
    top, bottom = min(h[1] for h in hull), max(h[1] for h in hull)
    centre, width = (right + left) // 2, right - left
    if not (W*.22 < width < W*.84 and .4*W < centre < .6*W and .43*H < bottom < .72*H
            and 0 < bottom-top < .4*width):
        return None
    white = [y for x, y in fold if abs(x-centre) < width*.28 and top-.45*width < y <= top]
    if len(white) < width or top-min(white) < .06*width:
        return None
    colour = tuple(int(median(c)) for c in list(zip(*hull))[2:])
    aspect = max(.7, min(1.05, 2*(bottom-min(white))/width))
    # The tips and their mirror image can cover part of either bank. Rebuild a
    # continuous channel across that whole band. Sampling only warm pixels leaves
    # dark triangular holes between the hull, the bank and the old reflection.
    rng = Random(934)
    start, stop = top-12, min(H-1, bottom+int(width*.58))
    def nearby(k):
        return water[min(water, key=lambda a: abs(k-a))]
    light, dark = nearby(start-3), nearby(stop)
    # Overlapping round shadows soften the edge of the reconstructed bank.
    def shade_mask(side):
        return [(y, rng.uniform(.10,.19)*width, rng.uniform(10,21))
                for y in range(start-side*4, stop+16, 16)]
    banks = [shade_mask(side) for side in (-1, 1)]
    for y in range(min(white)-4,stop):
        t = max(0, (y-start)/(stop-start))
        palette = nearby(y) if y < start else [a*(1-t)+b*t for a,b in zip(light, dark)]
        row = bytearray(rows[y])
        margin = (.55 + .06*t)*width
        edges = [[radius*(1-((y-cy)/ry)**2)**.5 for cy,radius,ry in shapes if abs(y-cy)<ry]
                 for shapes in banks]
        left_bank = centre-margin + max(edges[0],default=0)
        right_bank = centre+margin - max(edges[1],default=0) + width*.05
        shade = 0
        for x in range(W):
            if rng.random() < .08:
                shade = rng.randint(-6, 6)
            d = min(x-left_bank, right_bank-x)
            r,g,b = row[3*x:3*x+3]
            if y < start:
                if abs(x-centre) < width*.28 and r > 165:
                    row[3*x:3*x+3] = bytes(palette)
                continue
            distance = abs(x-centre)
            if distance > width*.61:
                continue
            blend = min(1., (y-start+1)/12, (stop-y)/8, (width*.61-distance)/(.066*width))
            if distance < width*.27 and r > 165:
                blend = 1.
            if t>.7 and distance>width*.24:
                blend *= (1-t)/.3
            # Shade the channel continuously into the banks even where the
            # original drawing left no unobscured pixels in this scan line.
            shadow = .46 + .32*max(0.,min(1., d/3)) + .22*max(0.,min(1., (d+9)/27))
            fill = [max(0,min(255,round((v+shade)*shadow))) for v in palette]
            row[3*x:3*x+3] = bytes(round(a+(b-a)*blend) for a,b in zip((r,g,b), fill))
        rows[y] = bytes(row)
    return rows, colour, aspect


def _span(row, x0, x1, colour):
    a, b = max(0, ceil(x0)), min(W, ceil(x1))
    if b > a:
        row[3*a:3*b] = colour * (b-a)


def _face(rows, vertices, colour):
    """Scan-convert the projected paper facets."""
    edges = list(zip(vertices, vertices[1:] + vertices[:1]))
    for y in range(max(0, ceil(min(p[1] for p in vertices))), min(H, ceil(max(p[1] for p in vertices)))):
        limits = [a + (y-b)*(c-a)/(d-b) for (a,b),(c,d) in edges if (b <= y < d or d <= y < b)]
        if len(limits) >= 2:
            _span(rows[y], min(limits), max(limits), colour)


def _frame(background, colour, aspect, move, i):
    u = i/(COUNT-1)
    t = (move["shot"]-1)*5 + i/5
    x, y, radius = (a+(b-a)*u for a,b in zip(move["from"], move["to"]))
    y += 1.65*sin(t*2.35)
    roll, pitch = .08*sin(t*2.04), .025*sin(t*2.63)
    yaw = .18 + .09*sin(t*.73) + (.16*u if not move["direction"] else 0)
    rows = list(map(bytearray, background))
    # Soft moving light on the reconstructed water, independent of the boat.
    glints = Random(518)
    for j in range(95):
        sy = round(H*(.395+.42*glints.random())+sin(t*1.6+j))
        sx = W*(.32+.36*glints.random())+3*sin(j+t)
        span = glints.uniform(2,15)
        k = (.27+.17*sin(t*1.8+j))*glints.random()
        for xx in range(round(sx-span),round(sx+span)):
            for channel, value in enumerate((255,244,184)):
                idx = 3*xx+channel
                rows[sy][idx] += int((value-rows[sy][idx])*k)
    def point(a, h, z):
        elevation = h*cos(roll)-z*sin(roll)+a*sin(pitch)
        depth = z*cos(roll)+h*sin(roll)
        lateral, away = a*cos(yaw)+depth*sin(yaw), depth*cos(yaw)-a*sin(yaw)
        scale = radius/(1-.15*away)
        return x+scale*lateral, y-scale*(elevation-.17*away)
    def tint(value):
        return bytes(min(255, int(v*value)) for v in colour)
    a, b, l, r = point(-1,.4,0), point(1,.4,0), point(-.59,0,.1), point(.59,0,.1)
    crest, centre, keel = point(.08,aspect,0), point(0,.22,.33), point(.03,.008,.12)
    _face(rows,[a,point(0,.18,-.34),b,r,l],tint(.69))
    _face(rows,[point(-.56,.09,0),crest,keel],b'\xff\xfa\xe4')
    _face(rows,[crest,point(.57,.09,0),keel],b'\xff\xe6\xb7')
    _face(rows,[a,centre,l],tint(1.15))
    _face(rows,[b,r,centre],tint(1.06))
    _face(rows,[l,centre,keel],tint(.72))
    _face(rows,[r,keel,centre],tint(.86))
    # Reflect the projected hull in screen space, dissipating below the waterline.
    for j in range(2, int(radius*aspect)):
        src, dst = rows[round(y)-j], rows[round(y)+j]
        delta = round(3*sin(1.23*j+t*4)+sin(.45*j-t*6))
        mix = (.78-.56*j/radius)*(.87+.13*sin(j*1.72+t))
        for xx in range(round(x-radius),round(x+radius)):
            p, q = 3*xx,3*(xx+delta)
            if src[p]>src[p+1] and src[p]>120:
                for k in range(3):
                    dst[q+k] += int((src[p+k]-dst[q+k])*mix)
    for j in range(11):
        u = (j/11 + t*.14)%1
        px = x + sin(j*2.83+t)*radius*.49
        py = round(y + radius*u*.9)
        if py-y < radius*.56:
            _span(rows[py], px-5, px+6, b"\x71\xac\xa2")
    for j in range(5):
        phase = (j/5+t*.44)%1
        for side in (-1,1):
            cx = x + side*radius*(.37+phase*.47) - 10*phase*move["direction"]
            _span(rows[round(y+phase*6+.68*sin(t*3+j))],cx-7,cx+7,b'\x9f\xdd\xcd')
    return b''.join(b'\0'+row for row in rows)


def _chunk(tag, data):
    return struct.pack('>I',len(data)) + tag + data + struct.pack('>I',zlib.crc32(tag+data))


def render(rgb, move, check):
    sample = _sample(rgb)
    if sample is None:
        raise PermanentJobError("COMFY_MOTION_SUBJECT")
    image = bytearray(b'\x89PNG\r\n\x1a\n')
    image += _chunk(b'IHDR',struct.pack('>IIBBBBB',W,H,8,2,0,0,0))
    image += _chunk(b'acTL',struct.pack('>II',COUNT,1))
    seq = 0
    for i in range(COUNT):
        check()
        image += _chunk(b'fcTL',struct.pack('>IIIIIHHBB',seq,W,H,0,0,1,5,0,0))
        data = zlib.compress(_frame(*sample,move,i),1)
        if i:
            image += _chunk(b'fdAT',struct.pack('>I',seq+1)+data)
        else:
            image += _chunk(b'IDAT',data)
        seq += 2 if i else 1
    image += _chunk(b'IEND',b'')
    return bytes(image)


@contextmanager
def stage(ctx, workspace, source):
    motion = ctx.payload["request"]["extra_data"]["factory_shot"].get("motion")
    if not motion:
        yield
        return
    tools = ffmpeg.locate(ctx.settings.ffmpeg_candidates())
    if not tools:
        raise ResourceUnavailable("COMFY_MEDIA_TOOLS_REQUIRED")
    name = hash_payload(ctx.payload["request"]["extra_data"]["factory_shot"]) + ".png"
    target = workspace / name
    created = False
    raw = workspace / "surface.rgb"
    try:
        result = ffmpeg.run(tools.ffmpeg, ["-nostdin", "-v", "error", "-f", "png_pipe",
            "-protocol_whitelist", "file", "-threads", "1", "-i", str(source), "-frames:v", "1",
            "-vf", f"scale={W}:{H}", "-pix_fmt", "rgb24", "-f", "rawvideo", str(raw)],
            timeout=15, cancel=ctx.cancel)
        ctx.check_cancelled()
        if not result.ok or result.stderr or not raw.exists() or raw.stat().st_size != W*H*3:
            raise PermanentJobError("COMFY_MOTION_SUBJECT")
        guide = render(raw.read_bytes(), motion["move"], ctx.check_cancelled)
        with target.open("xb") as stream:
            created = True
            stream.write(guide)
        yield sha256_hex(guide)
    finally:
        if created:
            target.unlink(missing_ok=True)
        raw.unlink(missing_ok=True)
