"""Deterministic diagnostic GPU-probe children for the S1.2b tests: ``python probe_diag.py <mode>``.

Each mode behaves exactly one way; none of them imports an ASR runtime."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time


def main(mode: str) -> int:
    if mode == "ok":
        print(json.dumps({"ok": True, "error_code": None, "ctranslate2_version": "4.0.0", "driver_version": "616.92"}))
    elif mode == "gpu_fail":
        print(json.dumps({"ok": False, "error_code": "CUDA_UNAVAILABLE", "ctranslate2_version": None,
                          "driver_version": None}))
    elif mode == "skipped":                                 # the GPU lock was busy: nothing was tested (S1.2c)
        print(json.dumps({"ok": False, "error_code": "PROBE_SKIPPED_GPU_BUSY", "ctranslate2_version": None,
                          "driver_version": None}))
    elif mode == "skipped_but_crashed":
        print(json.dumps({"ok": False, "error_code": "PROBE_SKIPPED_GPU_BUSY", "ctranslate2_version": None,
                          "driver_version": None}))
        return 4
    elif mode == "crash":
        return 3
    elif mode == "garbage":
        print("this is not json")
    elif mode == "ok_but_nonzero_exit":
        print(json.dumps({"ok": True, "error_code": None, "ctranslate2_version": None, "driver_version": None}))
        return 5
    elif mode == "bad_code":
        print(json.dumps({"ok": False, "error_code": "lower case!", "ctranslate2_version": None, "driver_version": None}))
    elif mode == "deep":
        print("[" * 4000)                                   # bounded, but nested deeper than the JSON parser's recursion limit
    elif mode == "flood":
        sys.stdout.write("x" * 100_000)
        sys.stdout.flush()
    elif mode == "hang":
        grandchild = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"],
                                      stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with open(os.environ["PROBE_GRANDCHILD_PID_FILE"], "w", encoding="utf-8") as fh:
            fh.write(str(grandchild.pid))
        time.sleep(600)
    else:
        return 99
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
