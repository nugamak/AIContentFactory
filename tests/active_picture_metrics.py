"""Paired FFmpeg controls for acceptance_active_picture. No automatic bar detection."""
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean
from time import perf_counter

from factory.backend.core import ffmpeg
from test_oss_active_picture import plate

NAMES = ("blue", "piper-denis-ru-master", "tractor")
READ = ["-protocol_whitelist", "file", "-f", "mov", "-i"]
SW = "flags=lanczos:" + plate.COLOR


def run(tools, root, *args):
    out = ffmpeg.run(tools.ffmpeg, ["-nostdin", "-v", "error", "-n", *args], cwd=root, timeout=160)
    assert out.ok, out.stderr[-500:]
    return out.stdout


def audio(tools, root, path):
    args = ["-v", "error", *READ, str(path), "-select_streams", "a", "-show_packets",
            "-show_entries", "packet=stream_index,pts,dts,duration,data_hash:stream=time_base,channels,sample_rate",
            "-show_streams", "-show_data_hash", "sha256", "-of", "json"]
    out = ffmpeg.run(tools.ffprobe, args, cwd=root, timeout=20)
    assert out.ok
    meta = json.loads(out.stdout)
    stream, = meta["streams"]
    packets = [[p[k] for k in ("pts", "dts", "duration", "data_hash")] for p in meta["packets"]]
    assert len(packets) == 705
    return dict(packets=len(packets), channels=stream["channels"], clock=stream["time_base"],
                rate=stream["sample_rate"], sha256=sha256(json.dumps(packets).encode()).hexdigest())


def make(tools, work, k, picture):
    """Use raw takes plus the approved clock. Never remove the matte of a finished master."""
    kind = "picture" if picture else "canvas"
    name = f"{kind}{k}"
    started = perf_counter()
    files = []
    for i, clip in enumerate(NAMES):
        h = 854 if i == 1 else 270
        vf = plate.picture_filter(480, h, k)
        if not picture and h == 270:
            vf = f"pad=480:854:0:292:color=black,scale={480*k}:{854*k}:{SW}"
        segment = f"{name}-{i}.mp4"
        run(tools, work, *READ, clip + ".mp4", "-map", "0:v:0", "-an", "-filter_threads", "2",
            "-vf", vf + ",setsar=1", "-c:v", "libx264", "-threads", "2", "-preset", "veryfast",
            "-crf", "23", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_range", "tv", segment)
        files.append("file " + segment)
    (work / f"{name}.txt").write_text("\n".join(files) + "\n", encoding="ascii")
    target = f"{name}.mp4"
    run(tools, work, "-protocol_whitelist", "file", "-f", "concat", "-safe", "1", "-i", f"{name}.txt",
        *READ, "source.mp4", "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", target)
    seconds = round(perf_counter() - started, 3)
    sound = audio(tools, work, target)
    assert sound == audio(tools, work, "source.mp4")
    hashes = run(tools, work, *READ, target, "-map", "0:v:0", "-threads", "2", "-c:v", "rawvideo",
                 "-fps_mode", "passthrough", "-f", "framehash", "-hash", "sha256", "-")
    frames = [row.split(",") for row in hashes.splitlines() if row and row[0] != "#"]
    assert "#tb 0: 1/24" in hashes
    assert [int(r[2]) for r in frames] == list(range(360))
    assert all(int(r[4]) == 480 * 854 * k*k * 3 // 2 for r in frames)
    signature = sha256("".join(row[-1].strip() for row in frames[120:240]).encode()).hexdigest()
    stats = dict(sha256=sha256((work / target).read_bytes()).hexdigest(), seconds=seconds,
                 size=(work / target).stat().st_size, audio=sound, control=signature)
    return stats


def measure(tools, work, target, originals, shot, factor=None, *, plan_720=False):
    """Use the native clip, not either rendition, as the alignment reference."""
    if factor is None:
        # 720x406 at y=436 scales by 1.5. Extract Y before cropping its odd height.
        h, top = (609, 654) if plan_720 else (608, 656)
        w, band, fps = 1080, 8, 30
    else:
        w, h, top, band, fps = 480*factor, 270*factor, 292*factor, 4*factor, 24
    count = 5 * fps
    stem = NAMES[shot]
    seq = f"{Path(target).stem}-{stem}"
    ref = ["-protocol_whitelist", "file", "-f", "matroska", "-i", str(originals / (stem + ".webm"))]
    clock = f"settb=1/{fps},setpts=N,setsar=1"
    graph = (f"[0:v]trim=start_frame={shot*count}:end_frame={(shot+1)*count},extractplanes=y,crop={w}:{h}:0:{top},"
             f"{clock},split=4[a][b][c][d];"
             f"[1:v]setpts=PTS-STARTPTS,fps=24,trim=end_frame=120,fps={fps},"
             f"scale={w}:{h}:{SW},format=yuv420p,extractplanes=y,{clock},split=4[e][f][g][h];"
             f"[a][e]ssim=stats_file={seq}.ssim[s];"
             f"[b]crop={w}:{band}:0:0[t];[f]crop={w}:{band}:0:0[u];[t][u]psnr=stats_file={seq}.top[p];"
             f"[c]crop={w}:{band}:0:{h-band}[v];[g]crop={w}:{band}:0:{h-band}[z];"
             f"[v][z]psnr=stats_file={seq}.bottom[q];"
             f"[d]crop={w}:{h-2*band}:0:{band}[i];[h]crop={w}:{h-2*band}:0:{band}[j];"
             f"[i][j]psnr=stats_file={seq}.inside[r]")
    run(tools, work, *READ, target, *ref, "-filter_complex_threads", "2", "-filter_complex", graph,
        "-map", "[s]", "-map", "[p]", "-map", "[q]", "-map", "[r]", "-an", "-f", "null", "-")

    def values(ext, key="mse_y"):
        lines = (work / f"{seq}.{ext}").read_text(encoding="ascii").splitlines()
        rows = [dict(t.split(":", 1) for t in line.split() if ":" in t) for line in lines]
        assert [int(r["n"]) for r in rows] == list(range(1, count+1))
        return [float(r[key]) for r in rows]

    edges = [(x+y)/2 for x, y in zip(values("top"), values("bottom"), strict=True)]
    interior = mean(values("inside"))
    return dict(frames=count, band_px=band, edge_mse=round(mean(edges), 4), interior_mse=round(interior, 4),
                ssim_y=round(mean(values("ssim", "Y")), 6), edges=edges)


def compare(tools, work, originals, k):
    results = [make(tools, work, k, picture) for picture in (False, True)]
    assert results[0]["control"] == results[1]["control"]
    scores = {}
    for shot in (0, 2):
        a, b = [measure(tools, work, f"{kind}{k}.mp4", originals, shot, k)
                for kind in ("canvas", "picture")]
        wins = sum(x > y for x, y in zip(a.pop("edges"), b.pop("edges"), strict=True))
        scores[NAMES[shot]] = dict(canvas=a, picture=b, lower_edge_mse_frames=wins)
        assert b["edge_mse"] < a["edge_mse"] and b["ssim_y"] > a["ssim_y"]
        # Regression limit for this fixture. Do not equate it with a perceptual threshold.
        assert b["interior_mse"] <= a["interior_mse"] * 1.01
    return dict(canvas=results[0], picture=results[1], scores=scores)
