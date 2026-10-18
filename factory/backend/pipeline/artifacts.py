"""Helpers every S1 stage shares for run-owned artifacts (S1 plan §3.2 producer_key, §5.2 step 2, G2).

* ``producer_key``: the identity of a derived artifact (plan §3.2). The caller decides which inputs and
  parameters it covers; G8 keeps the TRANSCRIPT key off incidental output bytes.
* ``verify_complete`` / ``demote_complete``: before a COMPLETE row is reused its file must exist, have the
  recorded size and the recorded sha256 (plan G2). A row that fails is taken out of COMPLETE by a fenced
  transaction (the caller's) before the stage regenerates it, so the partial unique index never blocks it.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, update

from factory.backend.core.ids import utcnow
from factory.backend.database.models import Artifact
from factory.backend.pipeline.storage import MediaPaths

_art = Artifact.__table__
CHUNK = 8 * 1024 * 1024


def producer_key(artifact_class: str, input_sha256s: list[str], params: dict[str, Any], slot: str | None = None) -> str:
    """Plan §3.2: sha256(class + input sha256s + params hash + slot). Every input the output depends on."""
    payload = {"class": artifact_class, "inputs": input_sha256s, "params": params, "slot": slot}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def file_ok(path: Path, size: int) -> bool:
    return path.is_file() and path.stat().st_size == size


def sha256_checked(path: Path, check_cancelled: Callable[[], None] | None = None) -> str:
    """sha256 of a file, calling ``check_cancelled`` between chunks (plan §5.2 step 3)."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(CHUNK):
            digest.update(chunk)
            if check_cancelled is not None:
                check_cancelled()
    return digest.hexdigest()


def verify_complete(paths: MediaPaths, account_id: str, row: dict[str, Any],
                    check_cancelled: Callable[[], None] | None = None) -> bool:
    """G2: the file exists, has the recorded size and the recorded sha256."""
    path = paths.resolve_rel(account_id, row["rel_path"])
    if not file_ok(path, row["size_bytes"]):
        return False
    return sha256_checked(path, check_cancelled) == row["sha256"]


def demote_complete(conn: Connection, artifact_id: str, *, now: datetime | None = None) -> bool:
    """G2: COMPLETE -> FAILED inside the caller's fenced write transaction. True if a row changed."""
    return conn.execute(update(_art).where(_art.c.id == artifact_id, _art.c.state == "COMPLETE")
                        .values(state="FAILED", updated_at=now or utcnow())).rowcount == 1
