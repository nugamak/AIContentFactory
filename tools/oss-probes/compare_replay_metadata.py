"""Compare two pinned replay-marker parsers without contacting YouTube."""

import argparse
import ast
from hashlib import sha1, sha256
import json
import math
from pathlib import Path
import sys
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
TUBEHAUS_BLOB = "a8d898a746388283bd358e9e8ed6e61dbeca2c1b"
YTDLP_BLOB = "fe960f68b327b15265fc90b275d15899cc93b77f"
YTDLP_WHEEL = "68889fa4cd4a5fc89487cd0c53bb7e33ec1ec8213df249604a6a6bb7adde1992"


def git_blob(data):
    return sha1(f"blob {len(data)}\0".encode() + data).hexdigest()


def dig(value, *path):
    """Provide TubeHaus's shared dictionary/list lookup for fixture objects."""
    for key in path:
        try:
            value = value[key]
        except (IndexError, KeyError, TypeError):
            return None
    return value


def marker_response(ranges):
    markers = [{"startMillis": first, "durationMillis": length, "intensityScoreNormalized": score}
               for first, length, score in ranges]
    return {"frameworkUpdates": {"entityBatchUpdate": {"mutations": [
        {"payload": {"macroMarkersListEntity": {"markersList": {
            "markerType": "MARKER_TYPE_HEATMAP",
            "markers": markers,
            "markersDecoration": {"timedMarkerDecorations": [{"decorationTimeMillis": 1_000}]},
        }}}},
    ]}}}


def valid_range(row):
    values = tuple(row.get(field) for field in ("start_time", "end_time", "value"))
    if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in values):
        return False
    first, last, score = values
    return 0 <= first < last and 0 <= score <= 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("tubehaus", "wheel", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    tubehaus = args.tubehaus.read_bytes()
    if git_blob(tubehaus) != TUBEHAUS_BLOB or sha256(args.wheel.read_bytes()).hexdigest() != YTDLP_WHEEL:
        raise ValueError("The inputs must match the pinned TubeHaus file and yt-dlp wheel")
    with ZipFile(args.wheel) as release:
        if git_blob(release.read("yt_dlp/extractor/youtube/_video.py")) != YTDLP_BLOB:
            raise ValueError("The wheel extractor must match the pinned Git blob")
    tree = ast.parse(tubehaus, filename=str(args.tubehaus))
    function, = (node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "heat_from_next")
    namespace = {"_dig": dig}
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(args.tubehaus), "exec"), namespace)
    tubehaus_parse = namespace["heat_from_next"]
    sys.path[:0] = [str(ROOT), str(args.wheel.resolve())]
    from yt_dlp.extractor.youtube import YoutubeIE
    from factory.backend.discovery.youtube import parse_video

    regular = [(index * 2_000, 2_000, index / 10) for index in range(10)]
    irregular = [(0, 1000, .1), (1000, 1000, .2), (4000, 350, .9), (6500, 1500, .8)]
    irregular.extend((10_000 + i * 2_000, 2_000, .3) for i in range(7))
    malformed = [*regular, (-500, 300, .5), (21_000, -10, .6), (22_000, 2_000, 2), (24_000, "bad", .7)]
    cases = {
        "equal_intervals": marker_response(regular),
        "gaps_and_uneven_intervals": marker_response(irregular),
        "three_markers": marker_response(regular[:3]),
        "malformed_intervals": marker_response(malformed),
        "missing_markers": {},
    }
    results = {}
    for name, response in cases.items():
        tube = tubehaus_parse(response)
        yt_dlp = YoutubeIE._extract_heatmap(None, response) or []
        accepted = [row for row in yt_dlp if valid_range(row)]
        drift = None
        if len(accepted) == len(tube["heat"]) > 0:
            predicted = [index * tube["span"] / len(accepted) for index in range(len(accepted))]
            drift = round(max(abs(row["start_time"] - start) for row, start in zip(accepted, predicted, strict=True)), 3)
        results[name] = {
            "tubehaus_count": len(tube["heat"]),
            "tubehaus_span_s": tube["span"],
            "tubehaus_peak_s": tube["peak"],
            "yt_dlp_count": len(yt_dlp),
            "yt_dlp_valid_intervals": len(accepted),
            "tubehaus_equal_spacing_max_start_error_s": drift,
        }
    video = parse_video({
        "id": "YE7VzlLtp-4", "snippet": {"title": "Synthetic fixture"},
        "contentDetails": {"duration": "PT20S"}, "status": {"license": "creativeCommon"},
        "heatmap": [{"start_time": 0, "end_time": 2, "value": .3}],
    })
    if video is None:
        raise ValueError("The Factory video fixture must decode")
    packet = {
        "tubehaus_git_blob": TUBEHAUS_BLOB,
        "yt_dlp_extractor_git_blob": YTDLP_BLOB,
        "yt_dlp_wheel_sha256": YTDLP_WHEEL,
        "fixture_results": results,
        "factory_synthetic_video": {
            "duration_us": video.duration_us, "license": video.license, "stored_heatmap": hasattr(video, "heatmap"),
        },
    }
    with args.output.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(packet, out, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
