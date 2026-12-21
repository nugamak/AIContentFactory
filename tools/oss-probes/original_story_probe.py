"""Advisory measurements for three-shot trials. No slot mutation, eligibility or approval."""
import argparse
from difflib import SequenceMatcher
from itertools import permutations
import json
from pathlib import Path
from statistics import mean
import subprocess
from unicodedata import normalize


def canonical(text):
    return "".join(c for c in normalize("NFKC", text).casefold() if c.isalnum())


def measure_text(left, right):
    """Report the nearest prior beat per field. Reuse Daily's normalization and 0.85 measurement."""
    out = {}
    for key in ("dialogue", "action", "scene", "camera"):
        before, after = ([canonical(row[key]) for row in rows] for rows in (left, right))
        if not all(before + after):
            raise ValueError(f"Missing comparison data for {key}")
        matrix = [[SequenceMatcher(None, a, b, autojunk=False).ratio() for b in before] for a in after]
        out[key] = {"closest_prior": [row.index(max(row)) + 1 for row in matrix],
                    "similarities": [round(max(row), 4) for row in matrix],
                    "new_count": sum(max(row) < 0.85 for row in matrix)}
    return out


def thumbnails(video, ffmpeg):
    # This fixture puts its banner and subtitles outside the central 56% of the height.
    raw = subprocess.check_output([
        ffmpeg, "-nostdin", "-v", "error", "-threads", "2", "-f", "mov", "-i", str(video.resolve(strict=True)),
        "-vf", "fps=1,scale=36:64:flags=area,crop=36:36:0:14,format=gray", "-frames:v", "16",
        "-an", "-f", "rawvideo", "-"
    ], timeout=90)
    size = 36 * 36 * 5
    if len(raw) != 3 * size:
        raise ValueError("Expected 15 one-second samples")
    return [raw[i:i+size] for i in range(0, len(raw), size)]


def measure_frames(left, right):
    # Seek the best one-to-one assignment, including reordered scenes.
    costs = [[mean(abs(x - y) for x, y in zip(a, b, strict=True)) for a in left] for b in right]
    def distance(order):
        return mean(row[i] for row, i in zip(costs, order, strict=True))
    best = min(permutations(range(3)), key=distance)
    return {"ordered_mae": round(distance(range(3)), 3), "matched_mae": round(distance(best), 3),
            "closest_prior_order": [i+1 for i in best],
            "matched_per_shot": [round(costs[i][j], 3) for i, j in enumerate(best)]}


def inspect(pair, masters, ffmpeg):
    a, b = [json.loads(p.read_text(encoding="utf-8")) for p in pair]
    if not a.get("account_slug") or a["account_slug"] != b["account_slug"]:
        raise ValueError("Compare only within one account")
    for item in (a, b):
        if (item.get("schema") != "kadrdeck.original-recipe.v1" or
                [(s["start_s"], s["end_s"]) for s in item["shots"]] != [(0, 5), (5, 10), (10, 15)]):
            raise ValueError("Expected the three five-second recipe intervals")
    report = {"scope": "measurement_only", "plans": [item["plan_sha256"] for item in (a, b)],
              "languages": [item["metadata_draft"]["language"] for item in (a, b)],
              "fields": measure_text(a["shots"], b["shots"])}
    if masters:
        from hashlib import file_digest
        report["operator_supplied_masters"] = []
        for master in masters:
            with master.open("rb") as stream:
                report["operator_supplied_masters"].append(file_digest(stream, "sha256").hexdigest())
        report["picture"] = measure_frames(*(thumbnails(p, ffmpeg) for p in masters))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("briefs", type=Path, nargs=2)
    parser.add_argument("--masters", type=Path, nargs=2, help="Local Review MP4s in the same order, operator verified")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    args = parser.parse_args()
    print(json.dumps(inspect(args.briefs, args.masters, args.ffmpeg), indent=2))
