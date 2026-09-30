"""Recent structured log records for the Logs page.

Records were redacted when written (core/logging.py); they are redacted again
here in case an older file predates a new rule.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from factory.backend.core.logging import _redact_value

TAIL_BYTES = 256 * 1024


def _tail_lines(path: Path) -> list[str]:
    with path.open("rb") as fh:
        fh.seek(0, 2)
        size = fh.tell()
        fh.seek(max(0, size - TAIL_BYTES))
        data = fh.read().decode("utf-8", errors="replace")
    lines = data.splitlines()
    return lines[1:] if size > TAIL_BYTES else lines   # the first line may be cut


def recent_logs(logs_dir: Path, *, limit: int = 200, level: str | None = None) -> list[dict[str, Any]]:
    if not logs_dir.is_dir():
        return []
    records: list[dict[str, Any]] = []
    for path in sorted(logs_dir.glob("*.jsonl")):
        for line in _tail_lines(path):
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if not isinstance(record, dict):
                continue
            if level and str(record.get("level", "")).upper() != level.upper():
                continue
            record = _redact_value(record)
            records.append({
                "timestamp": record.pop("timestamp", None),
                "level": str(record.pop("level", "info")).upper(),
                "event": str(record.pop("event", "")),
                "source": path.stem,
                "fields": {k: v for k, v in record.items() if k not in ("logger",)},
            })
    records.sort(key=lambda r: r["timestamp"] or "", reverse=True)
    return records[:limit]
