"""Pass Factory timings through the exact AutoSubs WASI module and rebuild the shortlist."""

import argparse
import json
from pathlib import Path
import subprocess
from unittest.mock import patch

from long_dialogue_edges import ROOT, containing, reference_tracks, sha256
from factory.backend.asr.transcript import dumps, validate_document
from factory.backend.selection.config import selection_config
from factory.backend.selection.pool import build_pool
from factory.backend.selection.transcript_view import view_of
from factory.backend.selection.windows import INVALID_TIMING, enumerate_windows


RUNNER = Path(__file__).with_name("run_autosubs.cjs")


def export_timestamps(doc, path):
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for start, end in doc["speech_intervals_us"]:
            stream.write(f"V\t{start}\t{end}\n")
        for segment in doc["segments"]:
            stream.write(f'S\t{segment["start_us"]}\t{segment["end_us"]}\n')
            for word in segment["words"]:
                stream.write(f'W\t{word["start_us"]}\t{word["end_us"]}\n')


def replace_timestamps(doc, path):
    records = iter(path.read_text(encoding="utf-8").splitlines())
    changed = 0
    largest = 0
    for segment in doc["segments"]:
        for expected, entry in [("S", segment), *(("W", w) for w in segment["words"])]:
            row, left, right = next(records).split("\t")
            if row != expected:
                raise ValueError(f"WASI response row {row} does not match {expected}")
            start_us, end_us = int(left), int(right)
            delta = max(abs(start_us - entry["start_us"]), abs(end_us - entry["end_us"]))
            if row == "W":
                changed += delta > 0
                largest = max(largest, delta)
            entry["start_us"], entry["end_us"] = start_us, end_us
    if next(records, None) is not None:
        raise ValueError("Unexpected rows in WASI response")
    return changed, largest


def measure(pool, tracks, duration):
    return [
        {
            "start_us": c["start_us"],
            "end_us": c["end_us"],
            "inside_by_60_ms": [
                (500_000 <= t <= duration - 500_000) and bool(containing(tracks, t, 60_000))
                for t in (c["start_us"], c["end_us"])
            ],
        }
        for c in pool["candidates"]
    ]


def positive_endpoints(view, cfg, bounds):
    windows, excluded = enumerate_windows(view, cfg, bounds)
    remaining = [
        window for window in windows
        if view.words[window.first].end_us > view.words[window.first].start_us
        and view.words[window.end - 1].end_us > view.words[window.end - 1].start_us
    ]
    excluded[INVALID_TIMING] += len(windows) - len(remaining)
    return remaining, excluded


def evaluate_transcript(cfg, output, runner, ami):
    results = []
    paths = sorted(output.glob("*.numeric.json"))
    if len(paths) != 3:
        raise ValueError(f"{output} must contain all three meeting receipts")
    for case_path in paths:
        case = json.loads(case_path.read_bytes())
        meeting = case["meeting"]
        tracks = reference_tracks(ami, meeting, case["source_in_s"])
        original = (output / f"{meeting}.transcript.local.json").read_bytes()
        if sha256(original) != case["transcript_sha256"]:
            raise ValueError(f"{meeting}: wrong transcript")
        doc = json.loads(original)
        view = view_of(doc, transcript_sha256=sha256(original))
        old_pool = build_pool(view, cfg)
        with patch("factory.backend.selection.pool.enumerate_windows", positive_endpoints):
            positive_pool = build_pool(view, cfg)
        exported = output / f"{meeting}.autosubs-input.tsv"
        transformed = output / f"{meeting}.autosubs-output.tsv"
        export_timestamps(doc, exported)
        subprocess.run([*runner, str(exported), str(transformed)], check=True, timeout=30)
        word_changes, max_shift = replace_timestamps(doc, transformed)
        try:
            validate_document(doc)
            updated = build_pool(view_of(doc, transcript_sha256=sha256(dumps(doc))), cfg)
        except ValueError as exc:
            report = {"error": str(exc)}
        else:
            report = {"autosubs": measure(updated, tracks, doc["duration_us"])}
        results.append({
            "meeting": meeting, "source_in_s": case["source_in_s"], "word_changes": word_changes,
            "max_shift_us": max_shift, "factory": measure(old_pool, tracks, doc["duration_us"]),
            "positive_endpoint_control": measure(positive_pool, tracks, doc["duration_us"]), **report,
        })
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("node", "wasm", "ami", "output-dir"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    runner = [str(args.node), "--no-warnings", str(RUNNER), str(args.wasm)]
    cfg = selection_config(ROOT / "configs")
    output = args.output_dir
    results = {label: evaluate_transcript(cfg, directory, runner, args.ami)
               for label, directory in (("primary", output), ("holdout", output / "holdout"))}
    path = output / "autosubs-shortlist-comparison.json"
    path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    for cohort, cases in results.items():
        for case in cases:
            print(cohort, case["meeting"], case["word_changes"], case["max_shift_us"],
                  {key: (len(case[key]), sum(sum(c["inside_by_60_ms"]) for c in case[key]))
                   for key in ("factory", "positive_endpoint_control", "autosubs") if key in case},
                  case.get("error", ""), flush=True)


if __name__ == "__main__":
    main()
