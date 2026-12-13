"""DiscoveryRun: start, execute, cancel (spec §18A, §29A, §91, §121).

start_run
    One BEGIN IMMEDIATE transaction writes the run, its NET job and the audit
    row together, after checking the profile, that no run of it is already
    in flight and that the profile still has search calls today.

execute (the ``discovery.run`` job, NET worker)
    1. search the profile's queries, page by page, breadth first, inside
       the profile's remaining search calls (precheck, then trimmed plan);
       the video IDs found so far are checkpointed on the run row after
       every search call, so a retry continues where the last attempt
       stopped: at most the one call that was out when it stopped is
       sent (and booked) again;
    2. videos.list for every candidate, filters, channels.list, the
       channel baselines (bounded by configs/youtube.toml [limits]);
    3. ONE write transaction: Sources (dedup), DiscoveryEvents, metric
       snapshots and the deterministic scores, fenced on the run fence
       (below): a cancelled run or a worker whose job lease was reclaimed
       writes nothing;
    4. AI ranking in fixed batches (no transaction open during a call);
       each batch's scores are stored as soon as they are known; then
       COMPLETED.
    No transaction is ever open during a network or AI call. If the
    worker stops, the next attempt resumes: in step 1 after the last
    checkpointed search call, after step 1 from the checkpoint, after
    step 3 (results written, even zero) at step 4, after a stored batch
    at the next one. A batch whose call an earlier attempt already submitted is never
    sent again (it may have run and billed, spec §91A).

Failures
    A transient provider error before any search succeeded retries the run
    through the queue (it books its quota again); after some searches it
    keeps what it has and records a warning, so quota is not spent twice.
    A transient error after the search step retries from the checkpoint.
    Missing key, rejected key, quota stops and bad requests fail the run
    with a stable code and Factory wording; raw provider text is never
    stored. Cancel marks the run CANCELLED and cancels its job.

The run fence (P5-FENCE, ``jobs/fence.py``)
    The executor holds the lease token of its job. Everything it starts or
    records for the run (the checkpoint, the results, the AI scores, the final
    state, ``fail``, and through ``CallOwner`` / ``QuotaGuard`` every AI
    reservation, AI claim and quota booking) needs the run RUNNING and the job
    still held with that token, in the same transaction. A worker whose lease
    was reclaimed therefore stops, even if a newer attempt owns the run now.
    Not fenced on purpose: ``cancel_run`` and ``reconcile`` (control side) and
    the outcome records of requests already sent (the ``ai_calls`` finish and
    the quota ledger settle).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Connection, Engine, func, insert, select, update

from factory.backend.ai.calls import CallOwner, CallSuperseded, ChatRunner, settle_interrupted, subjects_sent
from factory.backend.core.ids import canonical_json, new_ulid, sha256_hex, utcnow
from factory.backend.core.logging import get_logger
from factory.backend.database.base import write_transaction
from factory.backend.database.models import AICall, DiscoveryEvent, DiscoveryRun, Job, Source, SourceScore
from factory.backend.discovery import profiles as profile_svc
from factory.backend.discovery import sources as src
from factory.backend.discovery.config import RankingConfig, YouTubeConfig, ranking_config, youtube_config
from factory.backend.discovery.provider import ChannelInfo, ProviderError, SearchQuery, VideoMetadata, VideoStats
from factory.backend.discovery.quota import QuotaGuard, QuotaRefused, RunStopped, search_calls_left
from factory.backend.discovery.ranking import AIItem, Component, Previous, ai_components, channel_outlier, velocity
from factory.backend.discovery.youtube import build_provider, credential_state, has_credential
from factory.backend.jobs import fence
from factory.backend.jobs.queue import JobQueue, JobSpec, enqueue_in
from factory.backend.jobs.states import ResourceClass
from factory.backend.discovery import acquisition
from factory.backend.services import audit
from factory.backend.settings import Settings

log = get_logger(__name__)

STAGE = "discovery.run"
MAX_ATTEMPTS = 3
OPEN_STATES = ("QUEUED", "RUNNING")
TERMINAL_STATES = ("COMPLETED", "FAILED", "CANCELLED")
PROVIDER = "YOUTUBE"

_runs = DiscoveryRun.__table__
_events = DiscoveryEvent.__table__
_sources = Source.__table__
_scores = SourceScore.__table__
_jobs = Job.__table__
_calls = AICall.__table__

# Failures a person must fix; retrying would not help.
PERMANENT_CODES = frozenset({"NO_CREDENTIAL", "INVALID_CREDENTIAL", "FORBIDDEN", "BAD_REQUEST",
                             "PROVIDER_QUOTA_EXHAUSTED"})


class RunError(Exception):
    """A run command was refused. ``code`` is stable for the UI; the message is safe to show."""

    def __init__(self, code: str, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


class RunFailed(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class RunRetry(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class RunGone(Exception):
    """This worker no longer owns the run (cancelled, finished, or its job lease was reclaimed): write nothing more."""


def data_origin(settings: Settings) -> str:
    return "FIXTURE" if settings.youtube_fixture_file is not None else "YOUTUBE_API"


# -- start ------------------------------------------------------------------------------------


def start_run(engine: Engine, settings: Settings, *, account_id: str, profile_id: str, account_niche: str,
              account_time_zone: str, trigger: str, actor: str, now: datetime | None = None,
              scheduled_since: datetime | None = None) -> dict[str, Any] | None:
    """Create the run and its job atomically. ``scheduled_since``: skip (None) if a scheduled run exists since."""
    cfg = youtube_config(settings.configs_dir)
    credential = credential_state(cfg, settings.youtube_fixture_file)
    if not has_credential(credential):
        raise RunError("NO_CREDENTIAL", "No YouTube API key is set. Add one with `factory youtube set-key`.")
    now = now or utcnow()
    with write_transaction(engine) as conn:
        profile = profile_svc.get_profile(conn, account_id, profile_id)
        if profile.status != "ACTIVE":
            raise RunError("PROFILE_NOT_ACTIVE", "This profile is paused or archived; resume it to run it.")
        params = profile_svc.ProfileParams.model_validate(profile.params)
        if scheduled_since is not None and conn.execute(select(_runs.c.id).where(
                _runs.c.profile_id == profile_id, _runs.c.trigger == "SCHEDULED",
                _runs.c.created_at >= scheduled_since).limit(1)).first() is not None:
            return None
        reconcile(conn, now)
        busy = conn.execute(select(_runs.c.id).where(_runs.c.profile_id == profile_id,
                                                     _runs.c.state.in_(OPEN_STATES)).limit(1)).first()
        if busy is not None:
            raise RunError("RUN_IN_PROGRESS", "A run of this profile is already queued or running.")
        left, reason = search_calls_left(conn, cfg, now, profile_id, params.daily_search_allocation)
        if left <= 0:
            raise RunError(reason or "QUOTA", _quota_message(reason))
        run_id = new_ulid()
        snapshot = {"profile": profile.params, "account_niche": account_niche, "account_time_zone": account_time_zone}
        conn.execute(insert(_runs).values(
            id=run_id, profile_id=profile_id, account_id=account_id, intent=profile.intent, provider=profile.provider,
            trigger=trigger, requested_by=actor, profile_version=profile.version, params=snapshot,
            params_sha256=sha256_hex(canonical_json(snapshot)), data_origin=data_origin(settings), state="QUEUED",
            attempts=0, warnings=[], counts={}, version=1, created_at=now))
        job = enqueue_in(conn, JobSpec(STAGE, ResourceClass.NET, {"run_id": run_id}, max_attempts=MAX_ATTEMPTS,
                                       idempotency_key=f"{STAGE}:{run_id}", account_id=account_id), now=now)
        conn.execute(update(_runs).where(_runs.c.id == run_id).values(job_id=job.job_id))
        audit.record(conn, actor=actor, action="discovery.run.start", entity_type="DISCOVERY_RUN", entity_id=run_id,
                     detail={"account_id": account_id, "profile_id": profile_id, "profile_version": profile.version,
                             "trigger": trigger, "data_origin": data_origin(settings),
                             "search_calls_left": left})
        return dict(conn.execute(select(_runs).where(_runs.c.id == run_id)).one()._mapping)


def _quota_message(code: str | None) -> str:
    return {
        "PROVIDER_QUOTA_EXHAUSTED": "YouTube reported today's quota as used up; searching resumes after midnight "
                                    "Pacific Time.",
        "FACTORY_ALLOWANCE_EXHAUSTED": "The Factory's daily YouTube allowance (search calls or metadata units) is "
                                       "used up.",
        "PROFILE_ALLOCATION_EXHAUSTED": "This profile's daily search calls are used up.",
    }.get(code or "", "No search calls are left today.")


def cancel_run(engine: Engine, queue: JobQueue, *, account_id: str, run_id: str, actor: str,
               now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    with write_transaction(engine) as conn:
        run = get_run(conn, account_id, run_id)
        if run.state in TERMINAL_STATES:
            raise RunError("RUN_FINISHED", "This run has already finished.")
        conn.execute(update(_runs).where(_runs.c.id == run_id, _runs.c.state.in_(OPEN_STATES)).values(
            state="CANCELLED", finished_at=now, error_code="CANCELLED", error_message="Cancelled by a person.",
            search_checkpoint=None, version=_runs.c.version + 1))
        # An unsent reservation can no longer be sent (the worker's claim fails); a call that is out stays
        # OUTCOME_UNKNOWN unless its worker still records the real answer.
        settle_interrupted(conn, discovery_run_id=run_id, now=now)
        audit.record(conn, actor=actor, action="discovery.run.cancel", entity_type="DISCOVERY_RUN", entity_id=run_id,
                     detail={"account_id": account_id, "from_state": run.state})
    if run.job_id:
        queue.cancel(run.job_id, reason="discovery run cancelled")
    with engine.connect() as conn:
        return dict(get_run(conn, account_id, run_id)._mapping)


def get_run(conn: Connection, account_id: str, run_id: str) -> Any:
    row = conn.execute(select(_runs).where(_runs.c.id == run_id, _runs.c.account_id == account_id)).first()
    if row is None:
        raise RunError("RUN_NOT_FOUND", "No such discovery run for this account.", status=404)
    return row


def reconcile(conn: Connection, now: datetime) -> int:
    """Close runs whose job ended without them (worker killed on its last attempt, job discarded)."""
    rows = conn.execute(select(_runs.c.id, _jobs.c.state).join(_jobs, _jobs.c.id == _runs.c.job_id).where(
        _runs.c.state.in_(OPEN_STATES), _jobs.c.state.in_(("FAILED", "DEAD_LETTER", "CANCELLED", "COMPLETED")))).all()
    for run_id, job_state in rows:
        cancelled = job_state == "CANCELLED"
        conn.execute(update(_runs).where(_runs.c.id == run_id, _runs.c.state.in_(OPEN_STATES)).values(
            state="CANCELLED" if cancelled else "FAILED", finished_at=now, search_checkpoint=None,
            error_code="CANCELLED" if cancelled else "WORKER_STOPPED",
            error_message="The run's job was cancelled." if cancelled
            else "The run stopped before it finished (its worker stopped on the last attempt).",
            version=_runs.c.version + 1))
        settle_interrupted(conn, discovery_run_id=run_id, now=now)
    return len(rows)


# -- execute ----------------------------------------------------------------------------------


@dataclass
class Candidate:
    external_id: str
    first_query_index: int
    page_index: int
    position: int
    matched_queries: list[str] = field(default_factory=list)
    video: VideoMetadata | None = None
    status: str = "KEPT"
    filter_reason: str | None = None


@dataclass
class Fetched:
    candidates: list[Candidate]
    channels: dict[str, ChannelInfo]
    baselines: dict[str, list[VideoStats]]
    search_calls: int
    warnings: list[dict[str, Any]]


@dataclass
class SearchProgress:
    """Step 1 so far: what the run's search calls found. Checkpointed after every call."""

    found: dict[str, Candidate] = field(default_factory=dict)
    tokens: dict[int, str | None] = field(default_factory=dict)
    pages_done: set[tuple[int, int]] = field(default_factory=set)      # (page, query index)
    search_calls: int = 0
    warnings: list[dict[str, Any]] = field(default_factory=list)
    complete: bool = False


def _warning(code: str, /, **params: Any) -> dict[str, Any]:
    """``code`` is positional-only, so a warning can carry a ``code=`` param (the provider's or quota's code)."""
    return {"code": code, "params": params}


@dataclass
class Executor:
    engine: Engine
    settings: Settings
    job_id: str | None = None
    attempt: int = 1
    max_attempts: int = MAX_ATTEMPTS
    # The worker's job lease token: the run fence (P5-FENCE). Required, there is no unfenced mode.
    lease_token: str = field(kw_only=True)
    check_cancelled: Callable[[], None] = lambda: None
    clock: Callable[[], datetime] = utcnow
    runner: ChatRunner | None = None
    runner_factory: Callable[[], ChatRunner] | None = None

    def __post_init__(self) -> None:
        if not self.lease_token:
            raise ValueError("Executor needs the lease token of the job it runs for")
        self.cfg: YouTubeConfig = youtube_config(self.settings.configs_dir)
        self.rank_cfg: RankingConfig = ranking_config(self.settings.configs_dir)

    def execute(self, run_id: str) -> dict[str, Any]:
        run = self._begin(run_id)
        if run is None:
            return {"run_id": run_id, "skipped": True}
        try:
            if not run.counts:                   # step 3 not done yet (it writes counts, even for zero hits)
                fetched = self._fetch(run)
                self._write_results(run, fetched)
            outcome = self._rank(run)
            self._finish(run_id, outcome)
            return {"run_id": run_id, "state": "COMPLETED"}
        except (RunGone, RunStopped, CallSuperseded):   # the run stopped or a newer attempt owns it
            return {"run_id": run_id, "skipped": True}
        except RunRetry as exc:
            if self.attempt < self.max_attempts:
                self._update(run_id, state="RUNNING", warning=_warning("RETRYING", attempt=self.attempt,
                                                                        reason=exc.code))
                raise
            self.fail(run_id, exc.code, exc.message)
            raise RunFailed(exc.code, exc.message) from None
        except RunFailed as exc:
            self.fail(run_id, exc.code, exc.message)
            raise

    # -- run row ----------------------------------------------------------------------------

    def _begin(self, run_id: str) -> Any | None:
        with write_transaction(self.engine) as conn:
            run = conn.execute(select(_runs).where(_runs.c.id == run_id)).first()
            if run is None or run.state in TERMINAL_STATES:
                return None
            if not fence.is_owner(conn, run_id, self.lease_token, running=False):
                return None                      # the job was reclaimed: a newer attempt owns the run
            conn.execute(update(_runs).where(_runs.c.id == run_id).values(
                state="RUNNING", attempts=self.attempt, started_at=run.started_at or self.clock(),
                version=_runs.c.version + 1))
            return conn.execute(select(_runs).where(_runs.c.id == run_id)).one()

    def _update(self, run_id: str, *, state: str, warning: dict[str, Any] | None = None) -> None:
        with write_transaction(self.engine) as conn:
            run = conn.execute(select(_runs.c.warnings).where(_runs.c.id == run_id)).first()
            if run is None or not fence.is_owner(conn, run_id, self.lease_token):
                return
            values: dict[str, Any] = {"state": state, "version": _runs.c.version + 1}
            if warning:
                values["warnings"] = [*run.warnings, warning]
            conn.execute(update(_runs).where(_runs.c.id == run_id).values(**values))

    def fail(self, run_id: str, code: str, message: str) -> None:
        """Close the run FAILED, only while this worker still holds its job (a stale worker changes nothing)."""
        with write_transaction(self.engine) as conn:
            closed = conn.execute(update(_runs).where(
                _runs.c.id == run_id, _runs.c.state.in_(OPEN_STATES),
                fence.run_owned(_runs.c.id, self.lease_token, running=False)).values(
                state="FAILED", finished_at=self.clock(), error_code=code[:40], error_message=message[:300],
                search_checkpoint=None, version=_runs.c.version + 1)).rowcount
            if closed:
                settle_interrupted(conn, discovery_run_id=run_id, now=self.clock())
        if not closed:
            return
        log.info("discovery.run.failed", run=run_id, code=code)

    # -- step 1-2: provider work, no transaction open -----------------------------------------

    def _guard(self, run: Any, params: profile_svc.ProfileParams) -> QuotaGuard:
        return QuotaGuard(self.engine, self.cfg, credential_state(self.cfg, self.settings.youtube_fixture_file),
                          run_id=run.id, profile_id=run.profile_id, account_id=run.account_id,
                          search_allocation=params.daily_search_allocation, clock=self.clock,
                          lease_token=self.lease_token)

    def _fetch(self, run: Any) -> Fetched:
        params = profile_svc.ProfileParams.model_validate(run.params["profile"])
        credential = credential_state(self.cfg, self.settings.youtube_fixture_file)
        if not has_credential(credential):
            raise RunFailed("NO_CREDENTIAL", "No YouTube API key is set. Add one with `factory youtube set-key`.")
        provider = build_provider(self.cfg, self.settings.youtube_fixture_file)
        guard = self._guard(run, params)
        progress = _from_checkpoint(run.search_checkpoint) if run.search_checkpoint else SearchProgress()
        if not progress.complete:
            self._search(provider, guard, run, params, progress)
        fetched = Fetched(list(progress.found.values()), {}, {}, progress.search_calls, progress.warnings)
        if not fetched.candidates:
            return fetched
        warnings = fetched.warnings
        self.check_cancelled()
        try:
            videos = provider.videos([c.external_id for c in fetched.candidates], guard)
        except QuotaRefused as exc:
            raise RunFailed(exc.code, str(exc)) from None
        except ProviderError as exc:
            raise self._provider_failure(exc, searched=False) from None
        for c in fetched.candidates:
            c.video = videos.get(c.external_id)
            self._filter(c, params)
        kept = [c for c in fetched.candidates if c.status == "KEPT" and c.video and c.video.channel_id]
        channel_ids = list(dict.fromkeys(c.video.channel_id for c in kept))   # type: ignore[union-attr]
        if channel_ids:
            self.check_cancelled()
            try:
                fetched.channels = provider.channels(channel_ids, guard)
            except (QuotaRefused, ProviderError) as exc:
                warnings.append(_warning("CHANNELS_UNAVAILABLE", code=getattr(exc, "code", "ERROR")))
        for channel_id in channel_ids[: self.cfg.limits.max_baseline_channels]:
            channel = fetched.channels.get(channel_id)
            if channel is None:
                continue
            self.check_cancelled()
            try:
                fetched.baselines[channel_id] = provider.recent_uploads(channel, self.cfg.limits.baseline_uploads, guard)
            except (QuotaRefused, ProviderError) as exc:
                warnings.append(_warning("BASELINE_UNAVAILABLE", code=getattr(exc, "code", "ERROR")))
                if isinstance(exc, QuotaRefused):
                    break
        if len(channel_ids) > self.cfg.limits.max_baseline_channels:
            warnings.append(_warning("BASELINE_LIMITED", channels=len(channel_ids),
                                     limit=self.cfg.limits.max_baseline_channels))
        return fetched

    def _save_checkpoint(self, run_id: str, progress: SearchProgress) -> None:
        """Video IDs, positions and page tokens only (no provider metadata), fenced on the run fence."""
        with write_transaction(self.engine) as conn:
            done = conn.execute(update(_runs).where(
                _runs.c.id == run_id, fence.run_owned(_runs.c.id, self.lease_token)).values(
                search_checkpoint=_to_checkpoint(progress), version=_runs.c.version + 1)).rowcount
        if not done:
            raise RunGone()

    def _search(self, provider: Any, guard: QuotaGuard, run: Any, params: profile_svc.ProfileParams,
                progress: SearchProgress) -> None:
        """Search calls the earlier attempts did not finish, checkpointing after each one, then mark step 1 done."""
        warnings = progress.warnings
        with self.engine.connect() as conn:
            left, reason = search_calls_left(conn, self.cfg, self.clock(), run.profile_id,
                                             params.daily_search_allocation)
        if left <= 0 and progress.search_calls == 0:
            raise RunFailed(reason or "QUOTA", _quota_message(reason))
        planned = params.search_calls_per_run()
        if progress.search_calls == 0 and left < planned:
            warnings.append(_warning("SEARCH_PLAN_TRIMMED", planned=planned, allowed=left, reason=reason))
        published_after = self.clock() - timedelta(days=params.freshness_days)
        found, tokens = progress.found, progress.tokens
        sent = 0                                              # this attempt's calls, against what is left today
        limit = self.cfg.limits.max_candidates_per_run
        stop = len(found) >= limit
        for page in range(params.pages_per_query):           # breadth first: page 1 of every query first
            for qi, text in enumerate(params.queries):
                if stop or sent >= left:
                    break
                if (page, qi) in progress.pages_done or (page > 0 and not tokens.get(qi)):
                    continue
                self.check_cancelled()
                query = SearchQuery(text, params.results_per_query, params.order, params.language, params.region,
                                    published_after, params.duration)
                try:
                    result = provider.search(query, tokens.get(qi) if page else None, guard)
                except QuotaRefused as exc:
                    if progress.search_calls == 0:
                        raise RunFailed(exc.code, str(exc)) from None
                    warnings.append(_warning("QUOTA_STOPPED_EARLY", code=exc.code,
                                             search_calls=progress.search_calls))
                    stop = True
                    break
                except ProviderError as exc:
                    searched = progress.search_calls > 0
                    if not searched or exc.code in PERMANENT_CODES - {"PROVIDER_QUOTA_EXHAUSTED"}:
                        raise self._provider_failure(exc, searched=searched) from None
                    kind = "QUOTA_STOPPED_EARLY" if exc.code == "PROVIDER_QUOTA_EXHAUSTED" else "SEARCH_STOPPED_EARLY"
                    warnings.append(_warning(kind, code=exc.code, search_calls=progress.search_calls))
                    stop = True
                    break
                sent += 1
                progress.search_calls += 1
                progress.pages_done.add((page, qi))
                tokens[qi] = result.next_page_token
                for hit in result.hits:
                    c = found.get(hit.external_id)
                    if c is None:
                        if len(found) >= limit:
                            if not any(w["code"] == "CANDIDATE_LIMIT" for w in warnings):
                                warnings.append(_warning("CANDIDATE_LIMIT", limit=limit))
                            continue
                        c = found[hit.external_id] = Candidate(hit.external_id, qi, page, hit.position)
                    if text not in c.matched_queries:
                        c.matched_queries.append(text)
                if len(found) >= limit:
                    stop = True                      # more search calls could not add a candidate
                self._save_checkpoint(run.id, progress)
        if not stop and sent >= left and self._pages_left(params, progress) \
                and not any(w["code"] in ("SEARCH_PLAN_TRIMMED", "QUOTA_STOPPED_EARLY") for w in warnings):
            # A resumed attempt found fewer calls left today than the pages still to fetch.
            warnings.append(_warning("QUOTA_STOPPED_EARLY", code=reason or "QUOTA",
                                     search_calls=progress.search_calls))
        progress.complete = True
        self._save_checkpoint(run.id, progress)

    @staticmethod
    def _pages_left(params: profile_svc.ProfileParams, progress: SearchProgress) -> bool:
        """Is there a page not fetched yet that could be fetched (page 1, or the next page of a fetched one)?"""
        return any((page, qi) not in progress.pages_done
                   and (page == 0 or ((page - 1, qi) in progress.pages_done and progress.tokens.get(qi)))
                   for page in range(params.pages_per_query) for qi in range(len(params.queries)))

    def _provider_failure(self, exc: ProviderError, *, searched: bool) -> Exception:
        if exc.transient and not searched:
            return RunRetry(exc.code, exc.message)
        return RunFailed(exc.code, exc.message)

    @staticmethod
    def _filter(c: Candidate, params: profile_svc.ProfileParams) -> None:
        v = c.video
        if v is None:
            c.status, c.filter_reason = "UNAVAILABLE", "NOT_RETURNED_BY_PROVIDER"
            return
        if v.channel_id and v.channel_id in params.excluded_channel_ids:
            c.status, c.filter_reason = "FILTERED_OUT", "EXCLUDED_CHANNEL"
        elif v.live_broadcast_content in ("live", "upcoming"):
            c.status, c.filter_reason = "FILTERED_OUT", "LIVE_OR_UPCOMING"
        elif params.min_views > 0 and v.views is None:
            c.status, c.filter_reason = "FILTERED_OUT", "VIEWS_NOT_REPORTED"
        elif params.min_views > 0 and v.views is not None and v.views < params.min_views:
            c.status, c.filter_reason = "FILTERED_OUT", "BELOW_MIN_VIEWS"
        elif params.negative_keywords and _mentions(v, params.negative_keywords):
            c.status, c.filter_reason = "FILTERED_OUT", "NEGATIVE_KEYWORD"

    # -- step 3: one write transaction ----------------------------------------------------------

    def _write_results(self, run: Any, fetched: Fetched) -> None:
        self.check_cancelled()
        now = self.clock()
        days = self.cfg.retention.days
        counts = {"search_calls": fetched.search_calls, "candidates": len(fetched.candidates), "kept": 0,
                  "filtered_out": 0, "unavailable": 0, "new_sources": 0}
        with write_transaction(self.engine) as conn:
            state = conn.execute(select(_runs.c.warnings).where(_runs.c.id == run.id)).one()
            if not fence.is_owner(conn, run.id, self.lease_token):
                raise RunGone()
            for c in fetched.candidates:
                url = f"https://www.youtube.com/watch?v={c.external_id}"
                row = src.ensure_source(conn, provider=PROVIDER, external_id=c.external_id, canonical_url=url, now=now)
                counts["new_sources"] += int(row.first_seen_at == now)
                if c.video is None:
                    src.mark_unavailable(conn, row, now=now)
                    counts["unavailable"] += 1
                else:
                    src.refresh_metadata(conn, row, provider=PROVIDER, video=c.video, url=url, now=now,
                                         retention_days=days)
                    channel = fetched.channels.get(c.video.channel_id or "")
                    prev_row = src.previous_snapshot(
                        conn, row.id, now - timedelta(hours=self.rank_cfg.velocity.min_snapshot_gap_hours), now)
                    src.add_snapshot(conn, source_id=row.id, provider=PROVIDER, run_id=run.id, video=c.video,
                                     channel=channel, now=now, retention_days=days)
                    if c.status == "KEPT":
                        baseline = fetched.baselines.get(c.video.channel_id or "")
                        previous = Previous(prev_row.observed_at, prev_row.views) if prev_row is not None else None
                        expires = now + timedelta(days=days)
                        outlier = channel_outlier(self.rank_cfg, c.video, baseline, now)
                        speed = velocity(self.rank_cfg, c.video, baseline, previous, now)
                        _insert_score(conn, outlier, source_id=row.id, account_id=None, run_id=run.id, now=now,
                                      expires_at=expires, version=self.rank_cfg.version)
                        if prev_row is not None and speed.inputs.get("observations") == 2:
                            expires = min(expires, prev_row.retain_until)   # never outlive the older snapshot
                        _insert_score(conn, speed, source_id=row.id, account_id=None, run_id=run.id, now=now,
                                      expires_at=expires, version=self.rank_cfg.version)
                    counts["kept" if c.status == "KEPT" else "filtered_out"] += 1
                src.add_event(conn, run_id=run.id, account_id=run.account_id, source_id=row.id, status=c.status,
                              filter_reason=c.filter_reason, matched_queries=c.matched_queries,
                              first_query_index=c.first_query_index, page_index=c.page_index, position=c.position,
                              now=now)
            conn.execute(update(_runs).where(_runs.c.id == run.id).values(
                counts=counts, warnings=[*state.warnings, *fetched.warnings], search_checkpoint=None,
                version=_runs.c.version + 1))

    # -- step 4: AI ranking, then the final transaction ----------------------------------------

    def _rank(self, run: Any) -> dict[str, Any]:
        now = self.clock()
        with write_transaction(self.engine) as conn:
            settle_interrupted(conn, discovery_run_id=run.id, now=now)   # an earlier attempt's calls
            sent = subjects_sent(conn, discovery_run_id=run.id)
        items = self._ai_items(run, now)
        owner = CallOwner(discovery_run_id=run.id, account_id=run.account_id, job_id=self.job_id,
                          lease_token=self.lease_token)
        params = run.params["profile"]
        profile = {"niche": run.params.get("account_niche"), "queries": params.get("queries", []),
                   "language": params.get("language"), "negative_keywords": params.get("negative_keywords", [])}
        # Desktop Discovery permits metadata and separately licensed originals only.
        # Neither an installed key nor a previous paid session authorizes a model request.
        runner = None if self.settings.desktop_discovery_only else self.runner
        if (not self.settings.desktop_discovery_only and runner is None
                and any(not it.done and it.video is not None for it in items)):
            try:
                runner = (self.runner_factory or (lambda: ChatRunner(self.engine, self.settings)))()
            except Exception as exc:  # noqa: BLE001 - a broken AI config must not lose the run's results
                log.warning("discovery.ai_ranking.unavailable", error=type(exc).__name__)
                runner = None
        outcome = ai_components(runner, self.rank_cfg, profile, items, owner, check_cancelled=self.check_cancelled,
                                sent=sent, on_batch=lambda batch: self._store_ai(run.id, batch))
        return {"reason": outcome.reason, "total": sum(1 for it in items if it.video is not None)}

    def _ai_items(self, run: Any, now: datetime) -> list[AIItem]:
        """Every kept Source of the run in result order: the same batches on every attempt."""
        with self.engine.connect() as conn:
            done = {r.source_id for r in conn.execute(select(_scores.c.source_id).where(
                _scores.c.run_id == run.id, _scores.c.score_kind == "NICHE_RELEVANCE")).all()}
            rows = conn.execute(select(_sources).join(_events, _events.c.source_id == _sources.c.id).where(
                _events.c.run_id == run.id, _events.c.status == "KEPT")
                .order_by(_events.c.first_query_index, _events.c.page_index, _events.c.position, _sources.c.id)).all()
        return [AIItem(r.id, video_from_source(r) if _available(r, now) else None, r.id in done) for r in rows]

    def _store_ai(self, run_id: str, batch: dict[str, tuple[Component, Component]]) -> None:
        """One batch's AI components, as soon as they are known. A Source whose metadata is gone gets none."""
        now = self.clock()
        with write_transaction(self.engine) as conn:
            run = conn.execute(select(_runs.c.account_id).where(_runs.c.id == run_id)).one()
            if not fence.is_owner(conn, run_id, self.lease_token):
                raise RunGone()
            sources = {r.id: r for r in conn.execute(select(_sources).where(_sources.c.id.in_(list(batch)))).all()}
            for source_id, pair in batch.items():
                row = sources.get(source_id)
                if row is None or not _available(row, now):
                    continue
                for comp in pair:
                    _insert_score(conn, comp, source_id=source_id, account_id=run.account_id, run_id=run_id,
                                  now=now, expires_at=row.refresh_due_at, version=self.rank_cfg.version)

    def _finish(self, run_id: str, outcome: dict[str, Any]) -> None:
        self.check_cancelled()
        now = self.clock()
        with write_transaction(self.engine) as conn:
            if not fence.is_owner(conn, run_id, self.lease_token):
                raise RunGone()
            judged = conn.execute(select(_scores.c.status, _scores.c.reasons).where(
                _scores.c.run_id == run_id, _scores.c.score_kind == "NICHE_RELEVANCE")).all()
            calls = conn.execute(select(func.count()).select_from(_calls).where(
                _calls.c.discovery_run_id == run_id, _calls.c.error_class.is_distinct_from("NOT_SENT"))).scalar_one()
            ok = sum(1 for r in judged if r.status == "OK")
            total = outcome["total"]
            reason = outcome["reason"] or next(
                (r.reasons[0]["code"] for r in judged if r.status == "NOT_COMPUTED" and r.reasons), None)
            summary = {"version": self.rank_cfg.version, "ai_role": self.rank_cfg.ai.role,
                       "ai_state": "COMPLETED" if ok >= total else "PARTIAL" if ok else "NOT_RUN",
                       "ai_reason": None if ok >= total else reason, "ai_calls": int(calls)}
            conn.execute(update(_runs).where(_runs.c.id == run_id).values(
                state="COMPLETED", finished_at=now, ranking=summary, error_code=None, error_message=None,
                search_checkpoint=None, version=_runs.c.version + 1))
            acquisition.schedule(conn, self.settings, run_id, now)
        log.info("discovery.run.completed", run=run_id, ai=summary["ai_state"])


def _available(row: Any, now: datetime) -> bool:
    return row.metadata_state == "AVAILABLE" and row.refresh_due_at is not None and row.refresh_due_at > now


def _to_checkpoint(progress: SearchProgress) -> dict[str, Any]:
    return {"search_calls": progress.search_calls, "warnings": progress.warnings, "complete": progress.complete,
            "tokens": {str(qi): token for qi, token in progress.tokens.items()},
            "pages_done": sorted([page, qi] for page, qi in progress.pages_done),
            "candidates": [{"id": c.external_id, "q": c.first_query_index, "page": c.page_index, "pos": c.position,
                            "matched": c.matched_queries} for c in progress.found.values()]}


def _from_checkpoint(data: dict[str, Any]) -> SearchProgress:
    """A checkpoint written before per-call checkpoints had no ``complete`` flag: it was always complete."""
    candidates = [Candidate(str(c["id"]), int(c["q"]), int(c["page"]), int(c["pos"]), list(c.get("matched") or []))
                  for c in data.get("candidates", [])]
    return SearchProgress(
        found={c.external_id: c for c in candidates},
        tokens={int(qi): token for qi, token in (data.get("tokens") or {}).items()},
        pages_done={(int(page), int(qi)) for page, qi in data.get("pages_done") or []},
        search_calls=int(data.get("search_calls", 0)), warnings=list(data.get("warnings") or []),
        complete=bool(data.get("complete", True)))


def _insert_score(conn: Connection, comp: Component, *, source_id: str, account_id: str | None, run_id: str,
                  now: datetime, expires_at: datetime, version: str) -> None:
    conn.execute(insert(_scores).values(
        id=new_ulid(), source_id=source_id, account_id=account_id, run_id=run_id, score_kind=comp.kind,
        scorer_version=version, status=comp.status, value=comp.value if comp.status == "OK" else None,
        unit=comp.unit, level=comp.level, reasons=list(comp.reasons), inputs_ref=comp.inputs_ref,
        inputs=comp.inputs or None, ai_call_id=comp.ai_call_id, computed_at=now, expires_at=expires_at))


def _mentions(video: VideoMetadata, words: tuple[str, ...]) -> bool:
    text = " ".join([video.title or "", " ".join(video.tags), (video.description or "")[:1000]]).lower()
    padded = f" {' '.join(''.join(ch if ch.isalnum() else ' ' for ch in text).split())} "
    for word in words:
        norm = " ".join("".join(ch if ch.isalnum() else " " for ch in word.lower()).split())
        if norm and f" {norm} " in padded:
            return True
    return False


def video_from_source(row: Any) -> VideoMetadata:
    meta = row.provider_metadata or {}
    return VideoMetadata(
        external_id=row.external_id, title=row.title, description=meta.get("description"),
        channel_id=row.channel_id, channel_title=row.channel_title, published_at=row.published_at,
        duration_us=row.duration_us, views=None, likes=None, comments=None, tags=tuple(meta.get("tags") or ()),
        category_id=meta.get("category_id"), default_language=meta.get("default_language"),
        default_audio_language=meta.get("default_audio_language"),
        live_broadcast_content=meta.get("live_broadcast_content"), thumbnail_url=meta.get("thumbnail_url"))
