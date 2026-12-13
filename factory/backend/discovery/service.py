"""Discovery commands and views for the API, the CLI and the scheduler (one Factory, account = tenant).

The routes stay thin: they resolve the account from the URL slug and call
these functions. Every account-scoped read filters by that account's ID.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from factory.backend.ai import budget
from factory.backend.discovery.acquisition import attach_transfers
from factory.backend.ai.registry import ProviderRegistry, UnknownProvider
from factory.backend.ai.roles import AIRole, RoutingError, load_routing_file, route_for
from factory.backend.config.enums import EntityStatus
from factory.backend.core.ids import utcnow
from factory.backend.core.logging import get_logger
from factory.backend.database.models import Account, DiscoveryProfile
from factory.backend.discovery import profiles as profile_svc
from factory.backend.discovery import runs as run_svc
from factory.backend.discovery import views
from factory.backend.discovery.config import ranking_config, youtube_config
from factory.backend.discovery.quota import SEARCH_BUCKET, bucket_status, used, quota_day
from factory.backend.discovery.youtube import credential_state, has_credential
from factory.backend.jobs.queue import JobQueue
from factory.backend.services.config_service import ConfigServiceError, resolve_for_account
from factory.backend.settings import Settings

log = get_logger(__name__)

# Budget windows for the factory-wide paid-AI caps (AN-6 default time zone).
BUDGET_TIME_ZONE = "Asia/Tashkent"


class AccountNotFound(LookupError):
    pass


@dataclass(frozen=True)
class AccountContext:
    id: str
    slug: str
    name: str
    status: str
    niche: str
    time_zone: str


def account_context(session: Session, slug: str) -> AccountContext:
    account = session.scalars(select(Account).where(Account.slug == slug)).first()
    if account is None:
        raise AccountNotFound(f"unknown account: {slug}")
    try:
        _a, resolved = resolve_for_account(session, slug, include_active_overrides=False)
    except ConfigServiceError as exc:
        raise AccountNotFound(str(exc)) from exc
    cfg = resolved.config.account
    return AccountContext(account.id, account.slug, account.name, account.status, cfg.broad_niche, cfg.timezone)


# -- status blocks ----------------------------------------------------------------------------


def youtube_status(engine: Engine, settings: Settings, now: datetime | None = None) -> dict[str, Any]:
    cfg = youtube_config(settings.configs_dir)
    state = credential_state(cfg, settings.youtube_fixture_file)
    with engine.connect() as conn:
        quota = bucket_status(conn, cfg, now or utcnow())
        allocated = profile_svc.allocated(conn)
    return {
        "credential": state, "ready": has_credential(state), "data_origin": run_svc.data_origin(settings),
        "quota": quota, "allocated_active": allocated,
        "factory_allowance": cfg.buckets[SEARCH_BUCKET].factory_allowance_per_day,
        "limits": cfg.limits.model_dump(), "retention_days": cfg.retention.days,
        "facts_checked": cfg.api.facts_checked,
    }


def ai_ranking_status(engine: Engine, settings: Settings) -> dict[str, Any]:
    """Can the metadata ranking role run? READY, PAID_AI_DISABLED, NO_PRICE, CAP_REACHED, NO_CREDENTIAL,
    NO_PROVIDER or CONFIG_ERROR."""
    rcfg = ranking_config(settings.configs_dir)
    policy = budget.read_policy(engine, BUDGET_TIME_ZONE)
    out: dict[str, Any] = {"role": rcfg.ai.role, "paid_ai": policy.public()}
    try:
        routing = load_routing_file(settings.configs_dir)
        route = route_for(engine, settings.configs_dir, AIRole(rcfg.ai.role))
        registry = ProviderRegistry.from_config(settings, routing)
    except (RoutingError, ValueError) as exc:
        log.warning("discovery.ai_status.config_error", error=type(exc).__name__)
        return {**out, "state": "CONFIG_ERROR"}
    # The same walk as ChatRunner.run: a ModelRef without a provider or a credential is skipped, but a paid
    # one that cannot reserve a budget stops the whole route there (no fallback after a budget refusal).
    # A cap that is not used up yet may still refuse one large reservation; the run then says so.
    state = "NO_PROVIDER"
    for ref in route.refs():
        try:
            provider = registry.get(ref.provider_id)
        except UnknownProvider:
            continue
        out.update(provider=ref.provider_id, model=ref.model_id, paid=provider.paid)
        if not provider.credential_ready():
            state = "NO_CREDENTIAL"
            continue
        entry = routing.entry(ref)
        if provider.paid and not policy.enabled:
            state = "PAID_AI_DISABLED"
        elif provider.paid and (entry is None or entry.price is None
                                or entry.price.currency != budget.BUDGET_CURRENCY):
            state = "NO_PRICE"                     # no budget can be reserved for it (spec §126)
        elif provider.paid and _cap_used_up(engine, policy):
            state = "CAP_REACHED"
        else:
            state = "READY"
        break
    return {**out, "state": state}


def _cap_used_up(engine: Engine, policy: budget.PaidAIPolicy) -> bool:
    with engine.connect() as conn:
        return budget.cap_used_up(conn, policy) is not None


# -- account-scoped views ------------------------------------------------------------------------


def overview(engine: Engine, settings: Settings, session: Session, ctx: AccountContext) -> dict[str, Any]:
    cfg = youtube_config(settings.configs_dir)
    now = utcnow()
    day = quota_day(cfg, now)
    with engine.connect() as conn:
        profiles = profile_svc.list_profiles(conn, ctx.id)
        runs = views.list_runs(conn, ctx.id, limit=20)
        for p in profiles:
            allocation = int(p["params"].get("daily_search_allocation", 0))
            spent = used(conn, SEARCH_BUCKET, day, profile_id=p["id"])
            p["quota_today"] = {"allocation": allocation, "used": spent, "left": max(0, allocation - spent)}
            p["last_run"] = next((r for r in runs if r["profile_id"] == p["id"]), None) or next(
                iter(views.list_runs(conn, ctx.id, limit=1, profile_id=p["id"])), None)
    try:
        defaults = profile_svc.default_params(session, _account_row(session, ctx.id), cfg).model_dump(mode="json")
    except profile_svc.ProfileError:
        defaults = None
    return {
        "account": {"id": ctx.id, "slug": ctx.slug, "name": ctx.name, "niche": ctx.niche, "time_zone": ctx.time_zone},
        "youtube": youtube_status(engine, settings, now),
        "ai": ai_ranking_status(engine, settings),
        "profiles": profiles, "runs": runs, "defaults": defaults,
    }


def _account_row(session: Session, account_id: str) -> Account:
    return session.get(Account, account_id)  # type: ignore[return-value]


def run_detail(engine: Engine, settings: Settings, ctx: AccountContext, run_id: str) -> dict[str, Any]:
    rank_cfg = ranking_config(settings.configs_dir)
    with engine.connect() as conn:
        run = views.one_run(conn, ctx.id, run_id)
        if run is None:
            raise run_svc.RunError("RUN_NOT_FOUND", "No such discovery run for this account.", status=404)
        results = views.run_results(conn, ctx.id, run_id, rank_cfg, utcnow())
        attach_transfers(conn, ctx.id, run, results["kept"])
    return {"run": run, "results": results}


def start_run(engine: Engine, settings: Settings, ctx: AccountContext, profile_id: str, *, actor: str,
              trigger: str = "MANUAL", scheduled_since: datetime | None = None) -> dict[str, Any] | None:
    if ctx.status != EntityStatus.ACTIVE.value:
        raise run_svc.RunError("ACCOUNT_NOT_ACTIVE", "This account is paused or archived.")
    row = run_svc.start_run(engine, settings, account_id=ctx.id, profile_id=profile_id, account_niche=ctx.niche,
                            account_time_zone=ctx.time_zone, trigger=trigger, actor=actor,
                            scheduled_since=scheduled_since)
    if row is None:
        return None
    with engine.connect() as conn:
        return views.one_run(conn, ctx.id, row["id"])


def cancel_run(engine: Engine, queue: JobQueue, ctx: AccountContext, run_id: str, *, actor: str) -> dict[str, Any]:
    run_svc.cancel_run(engine, queue, account_id=ctx.id, run_id=run_id, actor=actor)
    with engine.connect() as conn:
        return views.one_run(conn, ctx.id, run_id) or {}


# -- scheduler -------------------------------------------------------------------------------


def due_scheduled_runs(engine: Engine, settings: Settings, now: datetime | None = None) -> list[str]:
    """Start today's DAILY runs whose time has come (account time zone). Returns the new run IDs."""
    now = now or utcnow()
    started: list[str] = []
    with engine.connect() as conn:
        rows = conn.execute(select(DiscoveryProfile.__table__).where(
            DiscoveryProfile.__table__.c.status == "ACTIVE")).all()
    due = [r for r in rows if (r.params or {}).get("schedule") == "DAILY"]
    if not due:
        return started
    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    for profile in due:
        try:
            with factory() as session:
                account = session.get(Account, profile.account_id)
                if account is None or account.status != EntityStatus.ACTIVE.value:
                    continue
                ctx = account_context(session, account.slug)
            tz = ZoneInfo(ctx.time_zone)
            local = now.astimezone(tz)
            hh, mm = (int(x) for x in str(profile.params.get("schedule_time", "09:00")).split(":"))
            if local.time() < time(hh, mm):
                continue
            since = datetime.combine(local.date(), time.min, tzinfo=tz).astimezone(ZoneInfo("UTC"))
            run = start_run(engine, settings, ctx, profile.id, actor="scheduler", trigger="SCHEDULED",
                            scheduled_since=since)
            if run is not None:
                started.append(run["id"])
                log.info("discovery.scheduled_run.started", run=run["id"], profile=profile.id)
        except (run_svc.RunError, profile_svc.ProfileError) as exc:
            log.debug("discovery.scheduled_run.skipped", profile=profile.id, code=getattr(exc, "code", None))
        except Exception as exc:  # noqa: BLE001 - one broken profile must not stop the others' scheduled runs (P5-SCHED-ISOLATE)
            log.warning("discovery.scheduled_run.error", profile=profile.id, error=type(exc).__name__)   # never the message
    return started
