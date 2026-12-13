"""Queue and retain an account's reference measurements and their exact frame images."""
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select

from factory.backend.core import ffmpeg
from factory.backend.core.ids import hash_payload, sha256_hex, utcnow
from factory.backend.creative import reference_video
from factory.backend.creative.models import CreativeReference
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Job
from factory.backend.jobs.control import kill_switch_engaged
from factory.backend.jobs.queue import LeaseLost
from factory.backend.jobs.retry import PermanentJobError
from factory.backend.jobs.states import JobState
from factory.backend.workers.handlers import register

STAGE = "creative.reference.analysis"
UNSUCCESSFUL = {JobState.FAILED, JobState.CANCELLED, JobState.DEAD_LETTER}
REFERENCES = CreativeReference.__table__


def jobs(account: str):
    return select(Job).where(Job.account_id == account, Job.stage == STAGE)


def status(row: Job | None) -> dict:
    if not row:
        return {"job_id": None, "state": "NOT_STARTED", "analysis": None, "error_code": None}
    error = re.search(r"\bREFERENCE_[A-Z_]+\b", row.last_error or "")
    result = receipt(row)
    if row.state == JobState.COMPLETED and result is None:
        return {"job_id": row.id, "state": "FAILED", "analysis": None, "error_code": "REFERENCE_ANALYSIS_CHANGED"}
    return {"job_id": row.id, "state": row.state, "analysis": result,
            "error_code": (error[0] if error else "REFERENCE_JOB_FAILED") if row.state in UNSUCCESSFUL else None}


def receipt(row: Job) -> dict | None:
    result = row.result
    if row.state != JobState.COMPLETED or not result:
        return None
    if (result.get("schema") != reference_video.SCHEMA or result.get("source_sha256") != row.payload["digest"]
            or result.get("sha256") != hash_payload({key: value for key, value in result.items() if key != "sha256"})):
        return None
    return result


def source_range(analysis_id: str, analysis: dict, first: int, end: int) -> dict:
    times = {frame["ordinal"]: frame["source_us"] for frame in analysis["frames"]}
    times[analysis["decoded_frame_count"]] = analysis["duration_us"]
    if first not in times or end not in times or not 0 <= first < end:
        raise ValueError("Reference range must use measured boundary frames")
    return {"analysis_id": analysis_id, "source_sha256": analysis["source_sha256"],
            "start_frame": first, "end_frame_exclusive": end,
            "start_us": times[first], "end_us": times[end]}


def scene_id(analysis_id: str, first: int) -> str:
    return str(uuid5(NAMESPACE_URL, f"factory:reference:{analysis_id}:{first}"))


@register(STAGE)
def analyze(ctx) -> dict:
    ctx.check_cancelled()
    ctx.report_progress(deadline_in_s=180)
    payload = ctx.lease.payload
    account, digest = payload["account_id"], payload["digest"]
    with ctx.engine.connect() as conn:
        data = conn.scalar(select(REFERENCES.c.data).where(REFERENCES.c.account_id == account,
            REFERENCES.c.digest == digest, REFERENCES.c.media_type == "video/mp4"))
    if data is None or sha256_hex(data) != digest:
        raise PermanentJobError("REFERENCE_SOURCE_CHANGED")
    located = ffmpeg.locate(ctx.settings.ffmpeg_candidates())
    if not located or not located.ffprobe:
        raise PermanentJobError("REFERENCE_FFMPEG_MISSING")
    tools = ffmpeg.FFmpegTools(ffmpeg.encoding_binary(located.ffmpeg, "ffmpeg"),
                              ffmpeg.encoding_binary(located.ffprobe, "ffprobe"))
    with TemporaryDirectory(prefix="reference-", dir=ctx.attempt_dir) as temporary:
        workspace = Path(temporary)
        source = workspace / "reference.mp4"
        source.write_bytes(data)
        measured, images = reference_video.measure(source, tools, workspace, cancel=ctx.cancel)
        blobs = {}
        for frame in measured["frames"]:
            image = images[frame["ordinal"]].read_bytes()
            frame["sha256"] = sha256_hex(image)
            blobs[frame["sha256"]] = image
    ctx.check_cancelled()
    measured["source_sha256"] = digest
    measured["rights"] = payload["rights"]
    measured["rights_evidence_sha256"] = payload["rights_evidence_sha256"]
    measured["sha256"] = hash_payload(measured)
    with write_transaction(ctx.engine) as conn:
        running = conn.execute(select(Job.lease_expires_at).where(Job.id == ctx.lease.job_id,
            Job.account_id == account, Job.lease_token == ctx.lease.token, Job.state == JobState.RUNNING)).one_or_none()
        if not running or running.lease_expires_at <= utcnow() or kill_switch_engaged(conn):
            raise LeaseLost("Reference analysis lease is no longer active")
        existing = set(conn.scalars(select(REFERENCES.c.digest).where(REFERENCES.c.account_id == account,
                                                                     REFERENCES.c.digest.in_(blobs))))
        for key in blobs.keys() - existing:
            conn.execute(REFERENCES.insert().values(account_id=account, digest=key,
                         media_type="image/jpeg", data=blobs[key]))
    return measured
