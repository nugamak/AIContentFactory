"""Offline test fixture for a two-second break in one known Daily MP4. No product export path."""
from __future__ import annotations

import argparse
from hashlib import file_digest
import json
from pathlib import Path
import shutil
import subprocess
import tempfile


def identity(path):
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def splice(at, sound):
    """Fixed test clocks. One 15 s 30 fps movie and one 2 s card, both 1080p and stereo 48 kHz."""
    if at not in (5, 15):
        raise ValueError("This trial covers only the reviewed 5 s seam and the end.")
    # Keep one audio stream. Make the test break exactly 96000 samples per channel.
    ad = ("[1:a]atrim=end_sample=96000,afade=t=in:ns=960,afade=t=out:ss=95040:ns=960"
          if sound else "anullsrc=r=48000:cl=stereo,atrim=end_sample=96000")
    graph = (f"{ad},asetpts=N/SR/TB[spot];"
             "[1:v]trim=end_frame=60,setpts=N/(30*TB)[art];")
    if at == 15:
        return (graph + "[0:v]trim=end_frame=450,setpts=N/(30*TB)[first];"
                "[0:a]atrim=end_sample=720000,asetpts=N/SR/TB[old];"
                "[first][art]concat=n=2:v=1:a=0[v];[old][spot]concat=n=2:v=0:a=1[a]")
    return (graph + "[0:v]split=2[l][r];[0:a]asplit=2[x][y];"
            "[l]trim=end_frame=150,setpts=N/(30*TB)[first];"
            "[r]trim=start_frame=150:end_frame=450,setpts=N/(30*TB)[last];"
            "[x]atrim=end_sample=240000,asetpts=N/SR/TB[before];"
            "[y]atrim=start_sample=240000:end_sample=720000,asetpts=N/SR/TB[after];"
            "[first][art][last]concat=n=3:v=1:a=0[v];"
            "[before][spot][after]concat=n=3:v=0:a=1[a]")


def trials(ffmpeg, original, illustration, font, work):
    work.mkdir(exist_ok=False)
    hashes = {k: identity(f) for k, f in {"master": original, "art": illustration, "font": font}.items()}
    video = ["-c:v", "libx264", "-threads", "2", "-pix_fmt", "yuv420p", "-preset", "ultrafast",
             "-crf", "15", "-r", "30", "-fps_mode", "cfr", "-video_track_timescale", "30000",
             "-colorspace", "bt709", "-color_trc", "bt709", "-color_primaries", "bt709"]
    def run(*argv):
        subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-n", "-filter_complex_threads", "1",
                        "-threads", "2", *argv], check=True, timeout=300, cwd=work)

    # Authored tone, a visible moving label and a fixed CTA. Use the already licensed Inter file.
    with tempfile.TemporaryDirectory(dir=work) as folder:
        face = Path(folder) / "face.ttf"
        shutil.copyfile(font, face)
        run("-f", "image2", "-pattern_type", "none", "-loop", "1", "-framerate", "30",
            "-c:v", "png", "-i", illustration, "-f", "lavfi", "-i",
            "aevalsrc=0.052*sin(2*PI*440*t)|0.052*sin(2*PI*550*t):s=48000:d=2",
            "-vf", "scale=1080:1920:out_color_matrix=bt709:out_range=tv,setsar=1,format=yuv420p,"
            f"drawtext=fontfile={face.relative_to(work).as_posix()}:text='Запросите макет':fontsize=68:"
            "x=(w-text_w)/2:y=1450+80*max(0\\,1-2*t):fontcolor=white:box=1:boxborderw=26:boxcolor=0x142030",
            "-t", "2", *video, "-c:a", "pcm_s16le", "spot.mov")
    hashes["spot"] = identity(work / "spot.mov")
    for case, at, sound in [("silent", 5, False), ("stereo", 5, True), ("end", 15, False)]:
        run("-f", "mov", "-i", original, "-f", "mov", "-i", "spot.mov",
            "-filter_complex", splice(at, sound), "-map", "[v]", "-map", "[a]", *video,
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", case + ".mp4")
        hashes[case] = identity(work / (case + ".mp4"))
    if hashes["master"] != identity(original):
        raise ValueError("Source master changed during trial")
    (work / "inputs.json").write_text(json.dumps(hashes, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path, help="Local 15 s, 30 fps, HD BT.709 test MP4 with reviewed silence at 5 s")
    parser.add_argument("art", type=Path)
    parser.add_argument("font", type=Path)
    parser.add_argument("work", type=Path, help="New results folder")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    args = parser.parse_args()
    trials(args.ffmpeg, args.original.resolve(strict=True), args.art.resolve(strict=True),
           args.font.resolve(strict=True), args.work.resolve())
