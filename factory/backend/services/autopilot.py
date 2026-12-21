"""A local projection of existing work, with no scheduler or publication authority."""
from datetime import timedelta

from sqlalchemy import func, select

from factory.backend.core.ids import utcnow
from factory.backend.database.models import Account, ContentItem, DiscoveryProfile, Job, PipelineRun, Worker
from factory.backend.jobs import social_journal
from factory.backend.jobs.control import kill_switch_engaged
from factory.backend.jobs.states import ACTIVE, LEASABLE, JobState
from factory.backend.review.service import REVIEWABLE_RUN_STATE, reviewable
from factory.backend.services import daily_comfy
from factory.backend.services.social_daily_tables import profiles
from factory.backend.services.social_tables import links
from factory.backend.workers.registry import LIVE_STATES

ATTENTION = frozenset({JobState.PUBLISH_STATUS_UNKNOWN, JobState.FAILED, JobState.DEAD_LETTER,
                       JobState.WAITING_QUOTA, JobState.WAITING_RESOURCE, JobState.WAITING_APPROVAL})


def snapshot(engine, account, settings, zone):
    now = utcnow()
    with engine.connect() as conn:
        account_active = conn.scalar(select(Account.status).where(Account.id == account)) == "ACTIVE"
        workers = conn.scalars(select(Worker.kind).distinct().where(
            Worker.state.in_(LIVE_STATES),
            Worker.heartbeat_at >= now - timedelta(seconds=max(settings.heartbeat_s * 3, 15))))
        session = {
            "workers": sorted(workers),
            "paused": kill_switch_engaged(conn),
            "discovery": settings.desktop_discovery_only and settings.net_workers > 0,
            "cycle": bool(settings.desktop_cycle_sha and settings.gpu_enabled),
            "simulation": settings.desktop_social_mock_only and settings.pub_workers > 0,
        }
        searches = conn.execute(select(DiscoveryProfile.name, DiscoveryProfile.params).where(
            DiscoveryProfile.account_id == account, DiscoveryProfile.status == "ACTIVE",
            DiscoveryProfile.intent == "CLIP_SOURCE").order_by(DiscoveryProfile.id))
        scheduled = [{"name": r.name, "time": r.params.get("schedule_time")} for r in searches
                     if (r.params or {}).get("schedule") == "DAILY"]
        row = conn.execute(select(profiles.c.enabled, profiles.c.plan_version, profiles.c.automation,
                                  profiles.c.local_time, profiles.c.second_local_time, profiles.c.second_tick_job_id,
                                  profiles.c.timezone, Job.next_attempt_at, Job.state)
                           .outerjoin(Job, (Job.id == profiles.c.tick_job_id) & (Job.account_id == account))
                           .where(profiles.c.account_id == account)).one_or_none()
        daily = None
        if row:
            daily = {"enabled": row.enabled, "plan_version": row.plan_version, "automatic": bool(row.automation),
                     "wan_profile": row.automation.get("wan_profile", daily_comfy.PROFILE) if row.automation else None,
                     "time": row.local_time, "timezone": row.timezone,
                     "next": row.next_attempt_at if row.enabled and row.state in LEASABLE else None}
            if row.second_local_time:
                other = conn.execute(select(Job.next_attempt_at, Job.state).where(
                    Job.id == row.second_tick_job_id, Job.account_id == account)).one_or_none()
                second = other.next_attempt_at if row.enabled and other and other.state in LEASABLE else None
                daily["slots"] = [{"time": row.local_time, "next": daily["next"]},
                                  {"time": row.second_local_time, "next": second}]
                if second and (not daily["next"] or second < daily["next"]):
                    daily.update(time=row.second_local_time, next=second)
        # NEW also includes in-progress and failed suggestions. Use Review's own eligibility
        # predicate for both ordinary clips and whole generated episodes.
        candidates = conn.execute(select(
            ContentItem.id, ContentItem.pipeline_run_id, ContentItem.selection_source,
            ContentItem.current_edit_version_id, ContentItem.preview_state,
            ContentItem.suggestion_qa_state, PipelineRun.producer, PipelineRun.state,
        ).join(PipelineRun, PipelineRun.id == ContentItem.pipeline_run_id).where(
            PipelineRun.account_id == account, PipelineRun.state == REVIEWABLE_RUN_STATE,
            ContentItem.account_id == account, ContentItem.review_state == "NEW",
        ).order_by(ContentItem.updated_at.desc(), ContentItem.id.desc())).mappings()
        review = {"count": 0, "run": None, "item": None}
        for item in candidates:
            if reviewable(item, item):
                if not review["count"]:
                    review.update(run=item["pipeline_run_id"], item=item["id"])
                review["count"] += 1
        mock = (Job.account_id == account, Job.stage == social_journal.STAGE)
        social = {
            "destinations": conn.scalar(select(func.count()).select_from(links).where(
                links.c.account_id == account, links.c.auth_state == "MOCK_GRANTED")),
            "waiting": conn.scalar(select(func.count()).select_from(Job).where(
                *mock, Job.state.in_(LEASABLE | ACTIVE))),
            "next": conn.scalar(select(func.min(Job.next_attempt_at)).where(*mock, Job.state.in_(LEASABLE))),
            "confirmed": conn.scalar(select(func.count()).select_from(Job).where(
                *mock, Job.state == JobState.COMPLETED, Job.result["post_id"].as_string().like("mock:%"))),
        }
        attention = conn.execute(select(Job.id, Job.state, Job.stage).where(Job.account_id == account,
            Job.state.in_(ATTENTION))
            .order_by((Job.state == JobState.PUBLISH_STATUS_UNKNOWN).desc(), Job.updated_at.desc(),
                      Job.id.desc()).limit(5)).mappings().all()
        return {"active": account_active, "timezone": zone, "session": session, "searches": scheduled,
                "daily": daily, "review": review, "social": social, "attention": [dict(j) for j in attention]}
