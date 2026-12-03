"""Run OpenShorts' pinned boundary helper against the native English RHVoice word events."""
import argparse
import hashlib
import json
from pathlib import Path
from types import ModuleType
from slt_excerpt import choose_span


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clip_selection", type=Path)
    parser.add_argument("receipt", type=Path)
    args = parser.parse_args()
    raw = args.clip_selection.read_bytes()
    if hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest() != "940ea89120a32dcee0acb167bdc6814f0d00712f":
        raise ValueError("Expected the pinned OpenShorts clip_selection.py")
    upstream = ModuleType("openshorts_selection")
    exec(compile(raw, str(args.clip_selection), "exec"), vars(upstream))
    result = {}
    for mode, bounds in [("loose", (.1, 15.0)), ("constrained", (1.0, 1.2)), ("upstream_default", (15.0, 60.0))]:
        windows = original_interior = returned_interior = outside_bounds = unchanged = 0
        preserved = 0
        for line in json.loads(args.receipt.read_bytes())["samples"].values():
            rate = line["sample_rate"]
            duration = line["frames"] / rate
            words = [{"s": start[2] / rate, "e": end[2] / rate}
                     for start, end in zip(line["word_starts"], line["word_ends"], strict=True)]
            for i in range(len(words) - 2):
                span = choose_span(line, i+1, i+3, round(bounds[0]*1000), round(bounds[1]*1000))
                if span is not None:
                    a, b = span
                    starts, ends = line["word_starts"], line["word_ends"]
                    previous_end = ends[i-1][2] if i else 0
                    next_start = starts[i+3][2] if i+3 < len(starts) else line["frames"]
                    if not (previous_end <= a <= starts[i][2] <= ends[i+2][2] <= b <= next_start
                            and bounds[0]-1e-8 <= (b-a)/rate <= bounds[1]+1e-8):
                        raise ValueError("Selected-word excerpt violates its bounds")
                    preserved += 1
                points = [round((w["s"] + w["e"])/2, 3) for w in (words[i], words[i+2])]
                picked = upstream.snap_clip_to_words(*points, words, duration, min_duration=bounds[0], max_duration=bounds[1])
                windows += 1
                unchanged += tuple(points) == picked
                outside_bounds += not bounds[0]-1e-8 <= picked[1]-picked[0] <= bounds[1]+1e-8
                for values, original in [(points, True), (picked, False)]:
                    hits = sum(any(w["s"]+.0005 < p < w["e"]-.0005 for w in words) for p in values)
                    if original:
                        original_interior += hits
                    else:
                        returned_interior += hits
        result[mode] = {"windows":windows, "input_edges_inside_a_word":original_interior,
                        "returned_edges_inside_a_word":returned_interior, "returned_duration_outside_bounds":outside_bounds,
                        "returned_original":unchanged,
                        "selected_word_excerpt":{"complete_within_bounds":preserved, "infeasible":windows-preserved}}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
