"""The GPU probe child process (S1 plan §5.5 / G11): ``python -m factory.backend.workers.probe_child``.

It prints one JSON line (see ``gpu_probe``). The real probe body, a short CTranslate2 ``encode()`` under the
caller's timeout, needs the ASR runtime and is added by S1.2c as ``probe()``. Until then there is nothing to
test with, so this reports ``PROBE_NOT_CONFIGURED``: production must never answer "healthy" without a test.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from factory.backend.workers.gpu_probe import NOT_CONFIGURED


def probe() -> dict[str, Any]:
    """S1.2c replaces this with the real encode probe (imports ctranslate2 lazily, here, in the child only)."""
    return {"ok": False, "error_code": NOT_CONFIGURED, "ctranslate2_version": None, "driver_version": None}


def main() -> int:
    sys.stdout.write(json.dumps(probe()) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
