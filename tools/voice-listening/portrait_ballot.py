"""Build and score a label-blind comparison of two motions on the same CC0 portrait."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import secrets
import tempfile

from ballot import packet_id, score


CRITERIA = ("lip_sync", "naturalness")


def build(takes, destination, first):
    pairs, videos = [], []
    for language, held, blended in takes:
        sources = {}
        common = None
        for mode, (render_dir, daily_dir) in (("held", held), ("blended", blended)):
            render = json.loads((render_dir / "receipt.json").read_bytes())
            daily = json.loads((daily_dir / "receipt.json").read_bytes())
            raw = (daily_dir / "daily.mp4").read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if (daily["sha256"] != digest or daily["frames"][0]["sha256"] != render["mp4_sha256"] or
                    daily["narration"]["sha256"] != render["wav_sha256"] or
                    render.get("articulation", "held") != {"held": "held", "blended": "blend"}[mode] or
                    render["mouth_assets"] != ["teeth_base", "tongue01"] or
                    not render["voice"].startswith(language + "_") or (render["frames"], render["fps"]) != (360, 24)):
                raise ValueError(f"{language} {mode} differs from its expected Daily or render receipt")
            comparable = [render[k] for k in ("voice", "wav_sha256", "alignment_sha256", "shapes", "mouth_assets")]
            comparable.append(render.get("consonants", "legacy"))
            comparable.append(render.get("th_tongue_tip", False))
            comparable.extend(daily[k] for k in ("dimensions", "fps", "duration_s"))
            comparable.append(daily.get("reference_video_crf"))
            if common is not None and common != comparable:
                raise ValueError("Both motions require the same speech, clock, original poses and master settings")
            common = comparable
            sources[mode] = (digest, "data:video/mp4;base64," + base64.b64encode(raw).decode())
        if sources["held"][0] == sources["blended"][0]:
            raise ValueError("The two movies are identical")
        other = "held" if first == "blended" else "blended"
        sides = {"A": first, "B": other}
        pairs.append({"id": language, "criteria": list(CRITERIA), "engines": sides,
                      "sha256": {s: sources[m][0] for s, m in sides.items()}, "wav_sha256": common[1]})
        videos.append({"id": language, "video": {s: sources[m][1] for s, m in sides.items()}})
        first = other
    packet = packet_id(pairs)
    template = Path(__file__).with_name("portrait_sheet.html").read_text(encoding="utf-8")
    payload = json.dumps({"packet": packet, "pairs": videos}, separators=(",", ":"))
    if destination.exists():
        raise FileExistsError(destination)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp) / "sheet"
        (stage/"operator").mkdir(parents=True)
        (stage/"review.html").write_text(template.replace("PACKET_PAYLOAD", payload), encoding="utf-8")
        (stage/"operator/scoring-key.json").write_text(json.dumps({"packet": packet, "pairs": pairs}, indent=2),
                                                      encoding="utf-8")
        stage.rename(destination)
    return packet


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    pack = subs.add_parser("build")
    for arg in ("--ru-held", "--ru-blended", "--en-held", "--en-blended"):
        pack.add_argument(arg, nargs=2, metavar=("RENDER", "DAILY"), required=True, type=Path)
    pack.add_argument("destination", type=Path)
    tally = subs.add_parser("score")
    tally.add_argument("key", type=Path)
    tally.add_argument("ballot", type=Path)
    args = parser.parse_args()
    if args.action == "build":
        print(build([("ru", args.ru_held, args.ru_blended), ("en", args.en_held, args.en_blended)],
                    args.destination, secrets.choice(("held", "blended"))))
    else:
        key, answers = [json.loads(p.read_bytes()) for p in (args.key, args.ballot)]
        print(json.dumps(score(key, answers, criteria=CRITERIA), indent=2))
