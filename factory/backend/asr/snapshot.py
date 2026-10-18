"""The ASR part of ``pipeline_runs.config_snapshot`` and its append-only restart history (DECISIONS S1.2 re-pin).

The run's snapshot carries ``asr`` = the *effective* pin (``device`` decides the worker class, see
``stages.run_resource_class``) plus:

* ``requested``: the pin the run was created with. Written once, never overwritten, so a later fallback
  can always be audited against what was asked for.
* ``history``: one entry per restart, appended only: generation before / after, stages, reason, job, and the pin
  before / after for a re-pin (and the language before / after for a language override).

``apply_restart`` returns a new snapshot; nothing here mutates its input or removes an entry.
"""

from __future__ import annotations

import copy
import re
from datetime import datetime
from typing import Any

from factory.backend.asr.config import Profile
from factory.backend.asr.types import as_utc

REASON_RE = re.compile(r"^[A-Z0-9_]{1,48}$")
UNSET: Any = object()
PIN_FIELDS = ("device", "profile", "model", "compute_type", "est_vram_mb")


def pin_of(name: str, profile: Profile) -> dict[str, Any]:
    return {"device": profile.device, "profile": name, "model": profile.model, "compute_type": profile.compute_type,
            "est_vram_mb": profile.est_vram_mb}


def _bare(block: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in block.items() if k not in ("requested", "history")}


def history_of(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    return list(((snapshot or {}).get("asr") or {}).get("history") or [])


def restart_count(snapshot: dict[str, Any]) -> int:
    return len(history_of(snapshot))


def apply_restart(snapshot: dict[str, Any], *, at: datetime, from_generation: int, to_generation: int,
                  from_stage: str, to_stage: str, reason: str, job_id: str | None,
                  repin: dict[str, Any] | None = None, language: Any = UNSET) -> dict[str, Any]:
    """The snapshot after one restart. A re-pin replaces the effective pin; ``requested`` and earlier history stay."""
    if not REASON_RE.match(reason):
        raise ValueError(f"restart reason {reason!r} must match {REASON_RE.pattern}")
    at = as_utc(at)                                             # aware only; persisted as UTC
    new = copy.deepcopy(snapshot or {})
    block = new.get("asr")
    if not isinstance(block, dict):
        raise ValueError("the run has no pinned ASR configuration")
    before = _bare(block)
    block.setdefault("requested", before)                       # written once, never overwritten
    entry: dict[str, Any] = {
        "seq": len(block.get("history") or []) + 1, "kind": "ASR_REPIN" if repin is not None else "STAGE_REDIRECT",
        "at": at.isoformat(), "from_generation": from_generation, "to_generation": to_generation,
        "from_stage": from_stage, "to_stage": to_stage, "reason": reason, "job_id": job_id,
    }
    if repin is not None:
        missing = [f for f in PIN_FIELDS if f not in repin]
        if missing:
            raise ValueError(f"the new pin lacks {missing}")
        entry["from_pin"], entry["to_pin"] = before, {f: repin[f] for f in PIN_FIELDS}
        block.update(entry["to_pin"])
    if language is not UNSET:
        entry["language_from"], entry["language_to"] = new.get("language"), language
        new["language"] = language
    block["history"] = [*(block.get("history") or []), entry]
    return new


def verify_append_only(old: dict[str, Any], new: dict[str, Any]) -> None:
    """Raise ValueError unless ``new`` keeps ``requested`` and extends ``history`` (a test and audit helper)."""
    old_block, new_block = (old or {}).get("asr") or {}, (new or {}).get("asr") or {}
    if "requested" in old_block and new_block.get("requested") != old_block["requested"]:
        raise ValueError("the requested ASR pin was changed")
    old_history = old_block.get("history") or []
    if (new_block.get("history") or [])[:len(old_history)] != old_history:
        raise ValueError("the restart history was rewritten")
