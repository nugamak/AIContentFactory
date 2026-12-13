import argparse
import hashlib
import json
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile


def execute(args):
    trial = subprocess.run(
        args, check=False, capture_output=True, encoding="utf-8", timeout=30
    )
    return trial.returncode, trial.stdout, trial.stderr


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_evidence(folder):
    script = folder / "scripts/tests/test_evidence.py"
    source = folder / "skills/threejs-game-director/scripts/check_evidence.py"
    status, stdout, stderr = execute([sys.executable, "-IBX", "utf8", str(script)])
    count = re.search(r"Ran (\d+) tests?", stdout + stderr)
    assert status == 0 and count, stdout + stderr

    def capture_fixture(project, report_run):
        manifest = project / "artifacts/evidence.json"
        report = project / "artifacts/play.json"
        screenshot = project / "artifacts/play.png"
        write_json(manifest, {
            "version": 1, "runId": "factory-test",
            "captures": [{"mode": "desktop", "state": "active-play", "report": "artifacts/play.json"}],
        })
        screenshot.write_bytes(b"fixture is not a PNG:" * 100)
        write_json(report, {
            "runId": report_run, "mode": "desktop", "state": "active-play",
            "requestedState": "active-play", "appliedState": "active-play",
            "screenshotPath": str(screenshot), "result": {"ok": True},
            "consoleErrors": [], "pageErrors": [],
        })
        args = [sys.executable, "-IBX", "utf8", str(source), str(project), "--manifest", str(manifest)]
        return execute(args)

    with tempfile.TemporaryDirectory(prefix="factory-three-evidence-") as work:
        good, stdout_good, stderr_good = capture_fixture(Path(work), "factory-test")
        stale, stdout_stale, stderr_stale = capture_fixture(Path(work), "old-run")
    assert good == 0 and stale == 1, (stdout_good, stderr_good, stdout_stale, stderr_stale)
    return {
        "source_sha256": sha(source),
        "test_sha256": sha(script),
        "passed_upstream_tests": int(count[1]),
        "invalid_png_current_run_exit": good,
        "stale_play_run_exit": stale,
        "scope": "Filesystem manifest verification only. The invalid PNG fixture deliberately passes.",
    }


def test_retime(folder):
    script = folder / "video-use-to-hyperframes-transcript.mjs"
    with tempfile.TemporaryDirectory(prefix="factory-time-") as work:
        root = Path(work) / "Монтаж контроль"
        edl = root / "edl.json"
        write_json(edl, {"ranges": [
            {"source": "take", "start": 2, "end": 4},
            {"source": "no-transcript", "start": 0, "end": 0.5},
            {"source": "take", "start": 6, "end": 7},
        ]})
        write_json(root / "transcripts/take.json", {"words": [
            {"text": "first", "start": 1.75, "end": 2.25},
            {"text": "edge", "start": 4, "end": 4.25},
            {"text": "removed", "start": 5, "end": 5.25},
            {"text": "музыка", "type": "audio_event", "start": 6, "end": 6.125},
            {"text": "второй", "start": 6.25, "end": 6.75},
        ]})
        status, stdout, stderr = execute(["node", str(script), str(edl)])
        assert status == 0, stdout + stderr
        words = json.loads((root / "transcript.json").read_text(encoding="utf-8"))["words"]
        assert words == [
            {"text": "first", "start": 0, "end": 0.25},
            {"text": "edge", "start": 2, "end": 2},
            {"text": "музыка", "start": 2.5, "end": 2.625},
            {"text": "второй", "start": 2.75, "end": 3.25},
        ], words
        write_json(edl, {"ranges": [{"source": "no-transcript", "start": 0, "end": 1}]})
        empty, stdout_empty, stderr_empty = execute(["node", str(script), str(edl)])
        assert empty == 2, stdout_empty + stderr_empty
        persists = (root / "transcript.json").is_file()
    assert persists
    return {
        "source_sha256": sha(script),
        "node": execute(["node", "--version"])[1].strip(),
        "clock_seconds": words,
        "empty_exit": empty,
        "previous_output_exists_after_empty": persists,
    }


def test_shots(folder):
    script = folder / "validate_shots.py"
    plan = {"title": "План", "fps": 24, "width": 1920, "height": 1080, "shots": [
        {"id": "a", "action": "opens the door", "action_from_frame_1": True,
         "start": 0, "end": 120, "description": "Open the door",
         "reads": [{"read": "handle", "t": [1, 2]}],
         "camera": {"size": "close", "lens_mm": 35, "move": "locked"}},
        {"id": "b", "action": "puts down the cup",
         "start": 120, "end": 240, "description": "Put down the cup",
         "reads": [{"read": "cup", "t": [1, 2]}],
         "camera": {"size": "medium", "lens_mm": 50, "move": "locked"}},
    ]}
    with tempfile.TemporaryDirectory(prefix="factory-cinecode-") as work:
        path = Path(work) / "Сценарий 2 плана.json"
        args = [sys.executable, "-BX", "utf8", str(script), str(path)]
        write_json(path, plan)
        valid, yes, yes_stderr = execute(args)
        plan["shots"][1]["start"] = 121
        write_json(path, plan)
        gap, no, no_stderr = execute(args)
        plan["shots"][1]["start"] = 120
        plan["width"] = 0
        write_json(path, plan)
        zero_width, bad, bad_stderr = execute(args)
    assert valid == 0 and "WARNING" in yes, (yes, yes_stderr)
    assert gap == 1 and "ends 120, starts 121" in no, (no, no_stderr)
    assert zero_width == 0, (bad, bad_stderr)
    return {
        "source_sha256": sha(script),
        "words_check_sha256": sha(folder / "words_check.py"),
        "advisory_only_exit": valid,
        "advisory": [line for line in yes.splitlines() if line.startswith("WARNING")],
        "gap_exit": gap,
        "gap": [line for line in no.splitlines() if line.startswith("ERROR")],
        "zero_width_exit": zero_width,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Run offline Windows probes against pinned source files.")
    cli.add_argument("folder", type=Path)
    case = cli.parse_args().folder.resolve()
    for name, run in (("three", test_evidence), ("herk", test_retime), ("cine", test_shots)):
        result = run(case / name)
        result["platform"] = platform.platform()
        result["python"] = platform.python_version()
        write_json(case / (name + "-result.json"), result)
        print(name, json.dumps(result, ensure_ascii=True))
