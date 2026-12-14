"""Queue handlers for Discovery: ``discovery.run`` (NET) and ``discovery.retention`` (CPU)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.exc import OperationalError

from factory.backend.ai.calls import CallSuperseded
from factory.backend.core.logging import get_logger
from factory.backend.discovery import acquisition, production, retention
from factory.backend.discovery.config import youtube_config
from factory.backend.discovery.runs import STAGE as RUN_STAGE
from factory.backend.discovery.runs import Executor, RunFailed, RunRetry
from factory.backend.jobs.retry import PermanentJobError, TransientJobError
from factory.backend.workers.context import JobCancelled, JobContext
from factory.backend.workers.handlers import register

log = get_logger(__name__)


@register(production.STAGE)
def produce_review_clip(ctx: JobContext) -> dict[str, Any]:
    return production.prepare(ctx)


@register(acquisition.STAGE)
def permitted_original(ctx: JobContext) -> dict[str, Any]:
    return acquisition.acquire(ctx)


@register(RUN_STAGE)
def discovery_run(ctx: JobContext) -> dict[str, Any]:
    run_id = ctx.payload.get("run_id")
    if not isinstance(run_id, str) or not run_id:
        raise PermanentJobError("discovery.run needs a run_id")
    executor = Executor(ctx.engine, ctx.settings, job_id=ctx.lease.job_id, attempt=ctx.lease.attempt,
                        lease_token=ctx.lease.token, max_attempts=ctx.lease.max_attempts, check_cancelled=ctx.check_cancelled)
    try:
        return executor.execute(run_id)
    except RunRetry as exc:
        raise TransientJobError(f"{exc.code}: {exc.message}") from None
    except RunFailed as exc:
        raise PermanentJobError(f"{exc.code}: {exc.message}") from None
    except (JobCancelled, CallSuperseded, OperationalError):
        raise                          # cancelled or superseded: write nothing; SQLITE_BUSY: the queue retries it
    except Exception as exc:
        log.exception("discovery.run.internal_error", run=run_id, error=type(exc).__name__)
        executor.fail(run_id, "INTERNAL_ERROR", "Discovery stopped on an internal error; see the worker log.")
        raise PermanentJobError(f"INTERNAL_ERROR ({type(exc).__name__})") from None


@register(retention.STAGE)
def discovery_retention(ctx: JobContext) -> dict[str, Any]:
    return retention.purge(ctx.engine, youtube_config(ctx.settings.configs_dir))
