"""Independent Tavi v1 surface rig using the same pinned Mark inference and skin basis."""
import argparse
import ctypes
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).parent))
from authored_rigs import GEOMETRY_SHA, MAPPING_SHA, tavi_assets
from execute import CHANNELS, FPS, Monitor, Scene, inference, np, prepare_audio, retarget


def draw_face(scene, weights):
    draw = scene.ellipsoid
    for side, x, y, tilt in (("Left", -.246, .533, .075), ("Right", .219, .52, -.06)):
        aperture = .067 * (1 - weights["eyeBlink" + side] + weights["eyeWide" + side])
        draw((x, y, .677), (.116, aperture, .035), (230, 169, 79), tilt)
        draw((x, y, .703), (.026, aperture * .81, .018), (28, 54, 59), tilt)
        brow = weights["browOuterUp" + side] + weights["browDown" + side] + weights["browInnerUp"]
        draw((x, y + .139 + brow, .625), (.15, .026, .035), (46, 83, 91), tilt)

    opening = max(.008, .012 + weights["jawOpen"] + weights["mouthClose"] + weights["mouthFunnel"])
    width = .183 + weights["mouthPucker"] + weights["mouthStretchLeft"] + weights["mouthStretchRight"]
    center = .115 - .48 * opening
    draw((0, center, .571), (width + .026, opening + .035, .066), (109, 91, 77))
    draw((0, center, .616), (width, opening, .039), (40, 35, 38))
    if opening > .028:
        draw((0, center + .52 * opening, .64), (width * .71, opening * .17, .022), (229, 205, 159))
    for sign, side in ((-1, "Left"), (1, "Right")):
        draw((sign * width / 2, center + opening + weights["mouthSmile" + side], .623),
             (width * .60, .021, .036), (177, 123, 86), sign * .07)
    draw((0, center - opening, .619), (width * .93, .029, .040), (186, 139, 102))


def render(args, weights, geometry, mapping):
    gains = mapping["channels"]
    columns = [CHANNELS.index(channel) for channel in gains]
    if weights.shape != (FPS * args.seconds, len(CHANNELS)) or not np.isfinite(weights).all():
        raise ValueError("AVATAR_RIG_INPUT_INVALID")
    if np.min(weights) < 0 or np.max(weights) > 1:
        raise ValueError("AVATAR_RIG_INPUT_INVALID")
    scaled = weights[:, columns] * np.array(list(gains.values()))
    width, height = (540, 960) if args.profile == "standard" else (360, 640)
    scene = Scene(width, height)
    for _name, center, radii, material, tilt in geometry["parts"]:
        scene.ellipsoid(center, radii, material, tilt)
    base, depth = scene.rgb.copy(), scene.z.copy()
    command = [str(args.ffmpeg), "-nostdin", "-v", "error", "-protocol_whitelist", "pipe,file",
               "-f", "rawvideo", "-pixel_format", "rgb24", "-video_size", f"{width}x{height}", "-framerate", "30",
               "-i", "pipe:0", "-protocol_whitelist", "file", "-i", "audio.wav", "-map", "0:v", "-map", "1:a",
               "-c:v", "libx264", "-threads", "4", "-preset", "fast", "-crf", "17" if args.profile == "standard" else "21",
               "-pix_fmt", "yuv420p", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
               "-color_range", "tv", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-movflags", "+faststart",
               "-t", str(args.seconds), "-metadata", "comment=Factory Avatar recipe " + args.recipe_sha256, "avatar.mp4"]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        assert encoder.stdin is not None
        for row in scaled:
            np.copyto(scene.rgb, base)
            np.copyto(scene.z, depth)
            draw_face(scene, dict(zip(gains, row, strict=True)))
            encoder.stdin.write(scene.rgb.tobytes())
        encoder.stdin.close()
        if encoder.wait(timeout=45):
            raise RuntimeError("AVATAR_ENCODER_FAILED")


def main():
    parser = argparse.ArgumentParser()
    for name in ("model", "input", "ffmpeg"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--seconds", choices=(5, 15), type=int, required=True)
    parser.add_argument("--profile", choices=("economy", "standard"), required=True)
    parser.add_argument("--expression", choices=("natural", "subtle"), required=True)
    parser.add_argument("--recipe-sha256", required=True)
    args = parser.parse_args()
    geometry, mapping = tavi_assets()
    with Monitor() as monitor:
        start = time.monotonic()
        samples = prepare_audio(args)
        times, frames, metrics = inference(args, samples)
        shaped = time.monotonic()
        weights = retarget(args, times, frames)
        painting = time.monotonic()
        render(args, weights, geometry, mapping)
        end = time.monotonic()
    print(json.dumps({**metrics, **monitor.state, "retarget_s": painting - shaped,
                      "render_s": end - painting, "wall_s": end - start, "rig": geometry["id"],
                      "rig_sha256": GEOMETRY_SHA, "map_sha256": MAPPING_SHA, "output_frames": len(weights),
                      "jaw_peak": float(weights[:, CHANNELS.index("jawOpen")].max())}))


if __name__ == "__main__":
    if sys.platform == "linux":
        parent = os.getppid()
        if ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGKILL, 0, 0, 0) or parent == 1 or os.getppid() != parent:
            raise SystemExit("AVATAR_PROCESS_GUARD_FAILED")
    main()
