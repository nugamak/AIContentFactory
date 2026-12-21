"""Synthetic export list only. Test two distinct contracts independently of live access."""
from dataclasses import replace
from hashlib import sha256
import importlib.util
from pathlib import Path
from uuid import UUID

import pytest

SPEC = importlib.util.spec_from_file_location(
    "kd_export_return", Path(__file__).parents[1] / "tools/oss-probes/openmotion_return.py")
trial = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(trial)


def uid(n):
    return str(UUID(int=n))


PIN = trial.ExportPin("gaming", "offline", "a" * 64, "shot2", uid(1), uid(2), uid(3), "r1")
DATA = b"synthetic identity only"


def row():
    token = PIN.request()["requestId"]
    return dict(id=uid(4), jobId=uid(4), state="completed", requestId=token, idempotencyKey=token,
                workspaceId=uid(1), projectId=uid(2), versionId=uid(3), revision="r1",
                format="mp4", compositionPath="index.html", sizeBytes=len(DATA), sha256=sha256(DATA).hexdigest())


def test_exact_export_identity():
    assert len(PIN.request()["requestId"]) == 64
    result = trial.reconcile(PIN, uid(4), [row()], DATA, maximum_bytes=len(DATA))
    assert result["digest"] == sha256(DATA).hexdigest()
    assert result == trial.reconcile(PIN, uid(4), [row()], DATA, maximum_bytes=len(DATA))
    for arg in ({"account": "other"}, {"connection": "other"}, {"scene_id": "shot1"}, {"plan_sha256": "b"*64}):
        with pytest.raises(ValueError):
            trial.reconcile(replace(PIN, **arg), uid(4), [row()], DATA, maximum_bytes=len(DATA))


@pytest.mark.parametrize("changes", [
    {"revision": "r2"}, {"workspaceId": uid(2)}, {"projectId": uid(1)}, {"jobId": uid(5)},
    {"versionId": None}, {"format": "webm"}, {"compositionPath": "other.html"},
    {"sizeBytes": None}, {"requestId": None}, {"idempotencyKey": "other"},
    {"state": "unknown"}, {"state": "cancelling"}, {"state": "cancelled"}, {"state": "running"},
    {"state": "failed"}, {"state": "complete"}, {"sha256": None},
])
def test_export_mismatch(changes):
    with pytest.raises(ValueError):
        trial.reconcile(PIN, uid(4), [dict(row(), **changes)], DATA, maximum_bytes=1024)


def test_missing_or_ambiguous_never_means_retry():
    for records in ([], [row(), row()], [row(), dict(row(), id=uid(5), jobId=uid(5))]):
        with pytest.raises(ValueError):
            trial.reconcile(PIN, uid(4), records, DATA, maximum_bytes=1024)
    for data, limit in ((DATA, len(DATA)-1), (b"x"*len(DATA), len(DATA))):
        with pytest.raises(ValueError):
            trial.reconcile(PIN, uid(4), [row()], data, maximum_bytes=limit)
