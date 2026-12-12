"""Prepare bilingual frozen-text controls and independently annotated AMI word spans."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from xml.etree import ElementTree
from zipfile import ZipFile


RATE = 16_000
AMI_MEETINGS = ("ES2004a", "IS1009a", "TS3003a")
RUSSIAN_TEXT = (
    "Было двенадцать часов ночи. Митя Кулдаров, возбужденный, взъерошенный, "
    "влетел в квартиру своих родителей и быстро заходил по всем комнатам."
)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def decode(ffmpeg, asset, *, start=None, end=None):
    command = [ffmpeg, "-nostdin", "-v", "error"]
    if start is not None:
        command.extend(("-ss", f"{start:.6f}"))
    command.extend(("-i", asset))
    if end is not None:
        command.extend(("-t", f"{end - start:.6f}"))
    command.extend(("-map", "0:a:0", "-vn", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "pipe:1"))
    return subprocess.check_output(command, timeout=30)


def emit(root, key, pcm, text, language, reference, provenance):
    path = root / f"{key}.pcm"
    path.write_bytes(pcm)
    if not 0 < len(pcm) <= RATE * 2 * 29:
        raise ValueError(f"{key} must fit in one Whisper input")
    return {
        "key": key, "pcm_file": path.name, "pcm_sha256": digest(path), "samples": len(pcm) // 2,
        "transcript": text, "language": language, "reference": reference, **provenance,
    }


def ami_tracks(annotations, meeting):
    tracks = []
    with ZipFile(annotations) as source:
        names = sorted(n for n in source.namelist() if f"/{meeting}." in n and n.endswith(".words.xml"))
        for name in names:
            rows = []
            for entry in ElementTree.fromstring(source.read(name)).iter():
                start = entry.get("starttime")
                end = entry.get("endtime")
                token = (entry.text or "").strip()
                if start and end and token and entry.tag == "w" and (token[0].isalpha() or token[0].isdigit()):
                    left, right = float(start), float(end)
                    if left < right:
                        rows.append((left, right, token))
            tracks.append((name, rows))
    if len(tracks) < 2:
        raise ValueError(f"Missing AMI speaker word tiers for {meeting}")
    return tracks


def select_ami(tracks):
    examples = []
    for name, rows in tracks:
        other = [w for source, words in tracks if source != name for w in words]
        for index in range(1, len(rows) - 10):
            selection = rows[index:index + 10]
            start = selection[0][0] - .15
            end = selection[-1][1] + .15
            if start < 90 or end - start > 8:
                continue
            if rows[index - 1][1] > start or rows[index + 10][0] < end:
                continue
            if any(left < end and start < right for left, right, _ in other):
                continue
            examples.append((start, end, name, selection))
            break
    if not examples:
        raise ValueError("No matching isolated AMI ten-word span after 90 seconds")
    return min(examples)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("native-capture", "slt", "ami", "russian", "ffmpeg", "output-dir"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    native = json.loads(args.native_capture.read_bytes())
    clips = []
    for key, row in native["lines"].items():
        path = args.slt / f"{key}.wav"
        if digest(path) != row["wav_sha256"]:
            raise ValueError(f"{path.name} differs from the native timing capture")
        raw = decode(args.ffmpeg, path)
        for pad_ms in (0, 500):
            ref = [[word, start + pad_ms, end + pad_ms] for word, start, end in row["native_ms"]]
            clips.append(emit(args.output_dir, f"slt-{key}-{pad_ms}", bytes(pad_ms * 32) + raw,
                              row["prompt"], "en", ref, {
                                  "kind": "native-synthesis", "source_sha256": row["wav_sha256"],
                                  "prior_capture_key": key, "pad_ms": pad_ms,
                              }))
    annotations = args.ami / "ami_public_manual_1.6.2.zip"
    annotation_sha = digest(annotations)
    for meeting in AMI_MEETINGS:
        source = args.ami / f"{meeting}.Mix-Headset.wav"
        start, end, tier, selection = select_ami(ami_tracks(annotations, meeting))
        raw = decode(args.ffmpeg, source, start=start, end=end)
        ref = [[word, round((left - start) * 1000, 1), round((right - start) * 1000, 1)]
               for left, right, word in selection]
        clips.append(emit(args.output_dir, meeting, raw, " ".join(w[2] for w in selection), "en", ref, {
            "kind": "natural-forced-reference", "source_in_s": round(start, 6), "source_out_s": round(end, 6),
            "source_sha256": digest(source), "annotation_sha256": annotation_sha, "annotation_tier": tier,
        }))
    start, end = 7.7, 18.9
    clips.append(emit(args.output_dir, "ru-radost-first-sentences",
                      decode(args.ffmpeg, args.russian, start=start, end=end), RUSSIAN_TEXT, "ru", None, {
                          "kind": "natural-read-text", "source_in_s": start, "source_out_s": end,
                          "source_sha256": digest(args.russian),
                      }))
    (args.output_dir / "fixtures.json").write_text(json.dumps({
        "model": native["model"], "prior_capture_sha256": digest(args.native_capture), "cases": clips,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
