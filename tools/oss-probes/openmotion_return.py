"""Read-only trial of OpenMotion export records. No submission, fetch, approval or retry."""
from dataclasses import asdict, dataclass
from hashlib import sha256
import re
from uuid import UUID

from factory.backend.core.ids import hash_payload


@dataclass(frozen=True)
class ExportPin:
    # Construct only from an existing trusted binding, never from imported template JSON.
    account: str
    connection: str
    plan_sha256: str
    scene_id: str
    workspace: str
    project: str
    version: str
    revision: str

    def request(self):
        if (not all(isinstance(v, str) and v.strip() for v in asdict(self).values())
                or not re.fullmatch("[0-9a-f]{64}", self.plan_sha256)
                or any(str(UUID(v)) != v for v in (self.workspace, self.project, self.version))):
            raise ValueError("unbound project")
        spec = dict(expectedRevision=self.revision, expectedVersionId=self.version,
                    format="mp4", compositionPath="index.html")
        token = hash_payload(dict(scope=asdict(self), export=spec))
        return dict(spec, requestId=token, idempotencyKey=token)


def reconcile(pin, saved_job_id, records, data, *, maximum_bytes):
    """Match one exact completed record and already-staged bytes. All other outcomes stay unresolved."""
    request = pin.request()
    if (str(UUID(saved_job_id)) != saved_job_id or not isinstance(records, list)
            or not all(isinstance(row, dict) for row in records)):
        raise ValueError("invalid export identity")
    same = [row for row in records if row.get("requestId") == request["requestId"]
            or row.get("idempotencyKey") == request["idempotencyKey"]
            or saved_job_id in (row.get("id"), row.get("jobId"))]
    if len(same) != 1:
        raise ValueError("reconcile export history")
    match = dict(id=saved_job_id, jobId=saved_job_id, state="completed", projectId=pin.project,
                 workspaceId=pin.workspace, versionId=pin.version, revision=pin.revision,
                 requestId=request["requestId"], idempotencyKey=request["idempotencyKey"],
                 format="mp4", compositionPath="index.html")
    row = same[0]
    if (any(row.get(k) != v for k, v in match.items()) or type(row.get("sizeBytes")) is not int
            or not 0 < len(data) == row["sizeBytes"] <= maximum_bytes
            or row.get("sha256") != sha256(data).hexdigest()):
        raise ValueError("unverified result")
    # Identity receipt only. MIME, decoding, rights, timeline and Review remain downstream gates.
    return dict(job=saved_job_id, request=request["requestId"], digest=row["sha256"], size_bytes=len(data))
