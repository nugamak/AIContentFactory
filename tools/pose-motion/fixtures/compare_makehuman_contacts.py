"""Compare every native consonant event against a matched, verified Daily portrait master."""
import argparse
import base64
from html import escape
import io
import json
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from makehuman_speech import PHONE_SHAPES
from piper_cues import contact_events
from verify_makehuman_daily import verify


WIDTH, HEIGHT, LEFT, TOP = 144, 96, 168, 408
TRANSITIONS = {("legacy", "ff"): ("G", "ff"), ("ff", "ff-th"): ("H", "th"),
               ("ff-th", "ff-th-dd"): ("I", "dd"), ("ff-th-dd", "ff-th-dd-nn"): ("J", "nn")}
LABELS = {"ff": ("Прежняя форма", "Форма Ф / В"), "th": ("Без TH", "Форма TH"),
          "tip": ("Исходная TH", "TH с выдвинутым кончиком"), "dd": ("Без DD", "Форма DD для Т / Д"),
          "nn": ("Без nn", "Форма nn для Н")}


def mouth_pixels(movie, ffmpeg, top):
    raw = subprocess.check_output([ffmpeg, "-v", "error", "-i", movie, "-an", "-vf",
                                   f"crop={WIDTH}:{HEIGHT}:{LEFT}:{top}", "-pix_fmt", "rgb24",
                                   "-f", "rawvideo", "-"], timeout=45)
    return np.frombuffer(raw, np.uint8).reshape(360, HEIGHT, WIDTH, 3)


def differences(a, b):
    return np.max(np.abs(a.astype(np.int16) - b), axis=-1)


def audio_digest(movie, ffmpeg):
    result = subprocess.check_output([ffmpeg, "-v", "error", "-i", movie, "-map", "0:a:0", "-c", "copy",
                                      "-f", "streamhash", "-hash", "sha256", "-"], text=True, timeout=30)
    return result.strip().split("=")[-1]


def compare(before, after, voice, ffmpeg, ffprobe):
    movies, renders, receipts, scores = [], [], [], []
    for take, daily in (before, after):
        scores.append(verify(take, daily, voice, ffmpeg, ffprobe))
        renders.append(json.loads((take/"receipt.json").read_bytes()))
        receipts.append(json.loads((daily/"receipt.json").read_bytes()))
        movies.append(daily/"daily.mp4")
    old, new = renders
    pair = old.get("consonants", "legacy"), new["consonants"]
    old_tip, new_tip = [r.get("th_tongue_tip", False) for r in renders]
    if pair == ("ff-th", "ff-th") and (old_tip, new_tip) == (False, True):
        target, trial = "H", "tip"
        if old["shapes"] != new["shapes"] or old["frame_pose_keys"] != new["frame_pose_keys"]:
            raise ValueError("TH tip comparison requires identical morph weights")
    else:
        if pair not in TRANSITIONS or (pair[0] in ("ff-th", "ff-th-dd") and old_tip != new_tip):
            raise ValueError("Compare matched adjacent consonant profiles")
        target, trial = TRANSITIONS[pair]
    for key in ("voice", "wav_sha256", "alignment_sha256", "mouth_assets", "fps", "frames", "articulation"):
        if old[key] != new[key]:
            raise ValueError(f"Different render settings: {key}")
    if old["articulation"] != "blend" or old["mouth_assets"] != ["teeth_base", "tongue01"]:
        raise ValueError("Expected matched blended portraits with fitted oral meshes")
    for key in ("reference_video_crf", "dimensions", "duration_s", "fps"):
        if receipts[0][key] != receipts[1][key]:
            raise ValueError(f"Different Daily master settings: {key}")
    audio = [audio_digest(path, ffmpeg) for path in movies]
    if audio[0] != audio[1] or any(u["lag_samples"] for run in scores for u in run["utterances"]):
        raise ValueError("The matched soundtracks differ or an utterance moved")
    phones = {p: c for p, c in PHONE_SHAPES[pair[1]].items() if c == target}
    packet = json.loads((voice/"narration.alignment.json").read_bytes())
    rate = packet["sample_rate"]
    events = list(contact_events(packet["phonemes"], rate, phones))
    assigned = {f for _, _, _, frames in events for f in frames}
    if not events or {i for i, s in enumerate(new["shapes"]) if s == target} != assigned:
        raise ValueError("Native consonant events differ from the exported track")
    if any(s != old["shapes"][i] for i, s in enumerate(new["shapes"]) if i not in assigned):
        raise ValueError("Unrelated speech states differ between these masters")

    # Blending can affect one neighbour on each side of an assigned frame.
    control = [i for i in range(360) if all(abs(i - f) > 1 for f in assigned)]
    source = [mouth_pixels(take/"scene.mp4", ffmpeg, TOP - 126) for take, _ in (before, after)]
    source_diff = differences(*source)
    if np.any(source_diff[control] >= 16):
        raise ValueError("The source mouth changed outside the target transition windows")
    decoded = [mouth_pixels(path, ffmpeg, TOP) for path in movies]
    master_diff = differences(*decoded)
    changed = (master_diff >= 16).sum(axis=(1, 2))
    noise = int(changed[control].max())
    rows = []
    for phone, start, end, frames in events:
        # Show the strongest decoded contact, breaking ties by overlap with the actual audio.
        frame = max(frames, key=lambda f: (int(changed[f]), min(24*end, (f+1)*rate) - max(24*start, f*rate)))
        # Count only changes present in both the source render and the delivered master.
        supported = ((source_diff[frame] >= 16) & (master_diff[frame] >= 16)).sum()
        if supported <= noise:
            raise ValueError(f"No contact above the unchanged-frame control at frame {frame}")
        visibility = {part: [r["mouth_visibility"][r["frame_pose_keys"][frame]][part]["pixels"]
                             for r in renders] for part in ("Teeth", "Tongue")}
        if trial == "tip":
            tips = [r["mouth_visibility"][r["frame_pose_keys"][frame]]["TongueTip"] for r in renders]
            visibility["TongueTip"] = [t["pixels"] for t in tips]
            if tips[1]["pixels"] <= tips[0]["pixels"]:
                raise ValueError(f"Tongue tip visibility did not increase at frame {frame}")
        rows.append({"phone": phone, "start_sample": start, "end_sample": end, "frames": frames,
                     "display_frame": frame, "source_and_master_pixels": int(supported),
                     "source_visibility_before_after": visibility,
                     "master_pixels_by_frame": [int(changed[f]) for f in frames]})
    result = {"voice": new["voice"], "profiles": list(pair), "trial": trial, "sample_rate": rate, "fps": new["fps"],
              "wav_sha256": new["wav_sha256"], "alignment_sha256": new["alignment_sha256"],
              "gltf_sha256": [r["gltf_sha256"] for r in renders], "audio_stream_sha256": audio[0],
              "master_sha256": [s["master_sha256"] for s in scores], "video_crf": receipts[0]["reference_video_crf"],
              "decoded_pose_matches": [s["decoded_pose_matches"] for s in scores],
              "utterances": [s["utterances"] for s in scores], "control_frames": len(control),
              "max_control_pixels": noise, "events": rows}
    return result, movies, decoded


def screening(result, movies, decoded, ffmpeg, destination):
    if destination.exists():
        raise FileExistsError(destination)
    trial = result.get("trial") or TRANSITIONS[tuple(result["profiles"])][1]
    before_label, after_label = LABELS[trial]
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp)/"review"
        stage.mkdir()
        font = ImageFont.truetype(str(Path(__file__).resolve().parents[3] /
                                  "factory/backend/review/fonts/inter-4.1/Inter-Regular.ttf"), 24)
        header = Image.new("RGB", (960, 42), "#172328")
        pen = ImageDraw.Draw(header)
        for x, label in ((240, before_label), (720, after_label)):
            pen.text((x, 21), label, font=font, anchor="mm", fill="white")
        header_path = Path(temp)/"header.png"
        header.save(header_path)
        filters = []
        for i in (0, 1):
            filters.extend([f"[{i}:v]split[p{i}][z{i}]", f"[p{i}]crop=480:600:0:126[pic{i}]",
                            f"[z{i}]crop={WIDTH}:{HEIGHT}:{LEFT}:{TOP},scale=432:288,pad=480:288:24:0[zoom{i}]"])
        filters += ["[pic0][pic1]hstack[pair]", "[zoom0][zoom1]hstack[zoom]",
                    "[2:v][pair][zoom]vstack=inputs=3:shortest=1[out]"]
        subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-i", movies[0], "-i", movies[1],
                        "-loop", "1", "-framerate", "24", "-i", header_path, "-filter_complex_threads", "1",
                        "-filter_complex", ";".join(filters), "-map", "[out]", "-map", "1:a:0", "-t", "15",
                        "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "copy",
                        "-movflags", "+faststart", stage/"compare.mp4"], timeout=120, check=True)
        if audio_digest(stage/"compare.mp4", ffmpeg) != result["audio_stream_sha256"]:
            raise ValueError("Screening audio differs from the verified master")
        rows = []
        for n, event in enumerate(result["events"], 1):
            f = event["display_frame"]
            both = Image.fromarray(np.concatenate([v[f] for v in decoded], axis=1))
            buf = io.BytesIO()
            both.save(buf, format="PNG")
            png = base64.b64encode(buf.getvalue()).decode("ascii")
            start, end = [event[k]/result["sample_rate"] for k in ("start_sample", "end_sample")]
            tip_counts = event["source_visibility_before_after"].get("TongueTip")
            tip_cell = f"<td>{tip_counts[0]} → {tip_counts[1]}</td>" if tip_counts else ""
            rows.append(f'<tr><td>{n}</td><td>/{event["phone"]}/</td><td>{start:.3f}–{end:.3f}</td>'
                        f'<td><button data-frame="{f}">Кадр {f}</button></td>'
                        f'<td><img width="288" height="96" src="data:image/png;base64,{png}" '
                        f'alt="Крупный план для события {n}, до и после"></td>{tip_cell}</tr>')
        title = f'{escape(result["voice"])} · {after_label}'
        tip_header = "<th>Видимый кончик, пиксели</th>" if trial == "tip" else ""
        page = ('<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" '
                'content="width=device-width, initial-scale=1"><title>' + title + '</title>'
                '<style>body{font:16px/1.5 system-ui;max-width:60rem;margin:auto;padding:1rem;color:#203238}'
                'video{width:100%;max-height:68vh;background:#172328}section{overflow:auto}td,th{padding:.4rem;'
                'text-align:left;border-bottom:1px solid #ccc}table{border-collapse:collapse}img{display:block}'
                'button{padding:.45rem;white-space:nowrap}</style><h1>' + title + '</h1>'
                '<video controls preload="metadata" playsinline src="compare.mp4"></video>'
                f'<p>Слева — {before_label.lower()}. Справа — {after_label.lower()}. Интервалы указаны '
                'по исходной записи. Нажмите номер кадра, чтобы остановить ролик на сравнении.</p>'
                '<section><table><thead><tr><th>№</th><th>Звук</th><th>Время, с</th><th>Кадр (с 0)</th>'
                '<th>До и после</th>' + tip_header + '</tr></thead><tbody>' + ''.join(rows) + '</tbody></table></section>'
                '<script>const v=document.querySelector("video");document.querySelectorAll("button").forEach('
                'b=>b.onclick=()=>{v.pause();v.currentTime=(Number(b.dataset.frame)+.5)/24})</script></html>')
        (stage/"review.html").write_text(page, encoding="utf-8")
        (stage/"measurements.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        stage.rename(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for mode in ("before", "after"):
        parser.add_argument("--" + mode, required=True, nargs=2, type=Path, metavar=("RENDER", "DAILY"))
    for item in ("voice", "ffmpeg", "ffprobe"):
        parser.add_argument(item, type=Path)
    parser.add_argument("--review", type=Path, help="Create a side-by-side movie and an offline event index")
    args = parser.parse_args()
    result, movies, decoded = compare(args.before, args.after, args.voice, args.ffmpeg, args.ffprobe)
    if args.review:
        screening(result, movies, decoded, args.ffmpeg, args.review)
    print(json.dumps(result, indent=2))
