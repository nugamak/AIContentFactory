"""Durable mock submission boundary used by cancel, recovery and the PUB worker."""
from sqlalchemy import select, update

from factory.backend.core.ids import utcnow
from factory.backend.database.models import Job
from factory.backend.jobs.states import JobState as S, check_transition
from factory.backend.services.social_tables import events

STAGE = "s3.social.mock"


def append(conn, job_id, kind, **data):
    conn.execute(events.insert().values(job_id=job_id, kind=kind, at=utcnow(), data=data))


def history(conn, job_id):
    return {r.kind: r.data for r in conn.execute(select(events.c.kind, events.c.data)
            .where(events.c.job_id == job_id).order_by(events.c.id))}


def settle(conn, job_id, state, now):
    """An interrupted submit cannot be taken again. A late bound receipt can finish its original job."""
    if state not in (S.RUNNING, S.PUBLISH_STATUS_UNKNOWN):
        return None
    recorded = history(conn, job_id)
    if "CONFIRMED" in recorded:
        target, error, post_id = S.COMPLETED, None, recorded["CONFIRMED"]["post_id"]
    elif "REFUSED" in recorded:
        target, error, post_id = S.FAILED, recorded["REFUSED"]["code"], None
    elif "SUBMITTING" in recorded:
        if "UNKNOWN" not in recorded:
            append(conn, job_id, "UNKNOWN")
        target, error, post_id = S.PUBLISH_STATUS_UNKNOWN, "MOCK_OUTCOME_UNKNOWN", None
    else:
        return None
    if target != state:
        check_transition(state, target)
        conn.execute(update(Job).where(Job.id == job_id, Job.state == state).values(
            state=target.value, last_error=error, result={"mode":"MOCK","phase":target.value,"post_id":post_id},
            lease_owner=None, lease_token=None, lease_expires_at=None, updated_at=now,
            finished_at=None if target == S.PUBLISH_STATUS_UNKNOWN else now))
    return target
