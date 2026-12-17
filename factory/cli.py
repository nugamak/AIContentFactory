"""Command line entry point: `factory <command>` (via factory.cmd or `uv run factory`)."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from factory import __version__
from factory.backend.settings import get_settings


def _session():
    from factory.backend.database.base import make_engine, make_session_factory

    settings = get_settings()
    engine = make_engine(settings.db_url)
    return engine, make_session_factory(engine)


def cmd_doctor(args: argparse.Namespace) -> int:
    from factory.backend.doctor import FAIL, Doctor, as_dicts, render_text

    checks = Doctor(get_settings(), quick=args.quick).run_all()
    if args.json:
        print(json.dumps(as_dicts(checks), ensure_ascii=False, indent=2))
    else:
        print(render_text(checks))
    return 1 if any(c.status == FAIL for c in checks) else 0


def cmd_comfy_status(args: argparse.Namespace) -> int:
    from factory.backend.core.comfy_wire import Unavailable
    from factory.backend.creative.comfy_recovery import inspect_attempt

    try:
        result = inspect_attempt(args.request, args.port)
    except Unavailable:
        print("Cannot read the local ComfyUI service. Verify that it is listening on the requested port.", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f"Cannot read the local ComfyUI attempt ({type(exc).__name__}): {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


def cmd_creative_cut(args: argparse.Namespace) -> int:
    from factory.backend.creative.reference_cut import create_cut
    from factory.backend.database.base import make_engine
    from factory.backend.review.service import ReviewError

    settings = get_settings()
    if not settings.db_path.is_file():
        print("CUT_DATABASE_REQUIRED", file=sys.stderr)
        return 1
    engine = make_engine(settings.db_url)
    try:
        with Path(args.packet).open("rb") as stream:
            data = stream.read(2 * 1024 * 1024 + 1)
        if len(data) > 2 * 1024 * 1024:
            print("CUT_PACKET_TOO_LARGE", file=sys.stderr)
            return 1
        narration = (args.narration, args.narration_rights, args.narration_evidence)
        result = create_cut(settings, engine, args.account, json.loads(data), args.shot, args.out,
                            narration_grant=narration if any(narration) else None, push_in_shots=args.push_in_shot)
    except ReviewError as exc:
        print(exc.code, file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f"Could not prepare the local cut ({type(exc).__name__}).", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    print(f"{Path(args.out).absolute() / 'cut' / result['output']}\nSHA-256 {result['sha256']}")
    return 0


def cmd_export_timeline(args: argparse.Namespace) -> int:
    from factory.backend.core import ffmpeg
    from factory.backend.creative.edit_timeline import export_timeline

    tools = ffmpeg.locate(get_settings().ffmpeg_candidates())
    if not tools or not tools.ffprobe:
        print("Configure FFmpeg and ffprobe with FACTORY_FFMPEG_DIR.", file=sys.stderr)
        return 1
    try:
        export_timeline(args.cut, args.out, tools)
    except (OSError, ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(args.out.absolute())
    return 0


def cmd_unpack_timeline(args: argparse.Namespace) -> int:
    from factory.backend.creative.edit_timeline import unpack_timeline

    try:
        project = unpack_timeline(args.bundle, args.out)
    except (OSError, ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(project)
    return 0


def cmd_relink_timeline(args: argparse.Namespace) -> int:
    from factory.backend.creative.edit_timeline import relink_timeline

    try:
        relink_timeline(args.timeline, args.out)
    except (OSError, ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(args.out.absolute())
    return 0


def cmd_fetch_replicate_video(args: argparse.Namespace) -> int:
    from factory.backend.core import ffmpeg
    from factory.backend.creative.replicate_result import ResultError, fetch

    tools = ffmpeg.locate(get_settings().ffmpeg_candidates())
    probe = ffmpeg.encoding_binary(tools.ffprobe, "ffprobe") if tools and tools.ffprobe else None
    if not probe:
        print("FFPROBE_REQUIRED", file=sys.stderr)
        return 1
    try:
        result = fetch(args.prediction, args.model, args.out, probe)
    except ResultError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except OSError:
        print("LOCAL_RESULT_UNAVAILABLE", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


def cmd_check_timeline_profile(args: argparse.Namespace) -> int:
    from factory.backend.core import ffmpeg
    from factory.backend.creative.edit_timeline import check_timeline_profile

    tools = ffmpeg.locate(get_settings().ffmpeg_candidates())
    if not tools or not tools.ffprobe:
        print("Configure FFmpeg and ffprobe with FACTORY_FFMPEG_DIR.", file=sys.stderr)
        return 1
    try:
        profile = check_timeline_profile(args.project, tools, args.render)
    except (OSError, ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print("Render profile matches" if args.render else "Set the editor project profile to", profile)
    return 0


def cmd_compare_encodes(args: argparse.Namespace) -> int:
    from factory.backend.core import ffmpeg
    from factory.backend.review.encode_comparison import compare

    tools = ffmpeg.locate(get_settings().ffmpeg_candidates())
    if not tools or not tools.ffprobe:
        print("compare-encodes requires a configured FFmpeg with libvmaf and FFprobe", file=sys.stderr)
        return 1
    try:
        result = compare(tools, args.reference, args.candidate, args.model)
    except (ValueError, OSError) as exc:
        print(f"compare-encodes: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


def _copy_ffmpeg(source: Path, target: Path) -> None:
    exe = ".exe" if sys.platform == "win32" else ""
    if not (source / f"ffmpeg{exe}").is_file():
        raise SystemExit(f"ffmpeg{exe} not found in {source}")
    target.mkdir(parents=True, exist_ok=True)
    for item in source.iterdir():
        if item.is_file():
            shutil.copy2(item, target / item.name)
    print(f"FFmpeg copied: {source} -> {target}")


def cmd_init(args: argparse.Namespace) -> int:
    settings = get_settings()
    settings.ensure_dirs()
    print(f"Data directories ready under {settings.data_dir}")
    if args.ffmpeg_from:
        _copy_ffmpeg(Path(args.ffmpeg_from), settings.project_root / "tools" / "ffmpeg" / "bin")
    cmd_db_upgrade(args)
    cmd_db_seed(args)
    return 0


def cmd_db_upgrade(_args: argparse.Namespace) -> int:
    from factory.backend.database.migrate import upgrade

    settings = get_settings()
    settings.ensure_dirs()
    backup = upgrade(settings.db_url, settings.db_path, settings.backups_dir)
    if backup:
        print(f"Backup written before upgrade: {backup}")
    print(f"Database at head: {settings.db_path}")
    return 0


def cmd_db_status(_args: argparse.Namespace) -> int:
    from factory.backend.database.migrate import current_revision, head_revision

    settings = get_settings()
    current, head = current_revision(settings.db_url), head_revision(settings.db_url)
    print(f"database: {settings.db_path}\ncurrent:  {current or 'empty'}\nhead:     {head}")
    return 0 if current == head else 1


def cmd_db_seed(_args: argparse.Namespace) -> int:
    from factory.backend.services.config_service import seed_from_files

    engine, factory = _session()
    try:
        with factory.begin() as session:
            report = seed_from_files(session, get_settings().configs_dir)
    finally:
        engine.dispose()
    created = ", ".join(report.accounts_created) or "none"
    print(f"Seed done. New accounts: {created}. New config versions: {report.versions_added}. "
          f"New feature flags: {report.flags_added}.")
    return 0


def cmd_config_show(args: argparse.Namespace) -> int:
    from factory.backend.services.config_service import freeze_snapshot, resolve_for_account

    engine, factory = _session()
    try:
        with factory.begin() as session:
            account, resolved = resolve_for_account(
                session, args.account, category_slug=args.category, campaign_slug=args.campaign
            )
            print(json.dumps(resolved.config_json, ensure_ascii=False, indent=2))
            print(f"\nconfig_hash:   {resolved.config_hash}\nsnapshot_hash: {resolved.snapshot_hash}")
            for source in resolved.sources:
                print(f"  {source['level']:<9} {source['entity_id']} v{source['version']}")
            if args.freeze:
                snapshot = freeze_snapshot(session, account, resolved)
                print(f"Frozen snapshot id: {snapshot.id}")
    finally:
        engine.dispose()
    return 0


def cmd_serve(_args: argparse.Namespace) -> int:
    import uvicorn

    from factory.backend.api.app import create_app
    from factory.backend.core.logging import configure_logging

    settings = get_settings()
    configure_logging(settings.logs_dir, settings.log_level)
    if not (settings.project_root / "frontend" / "dist" / "index.html").is_file():
        print("The web UI is not built yet: run `factory ui build` once. The API works without it.")
    print(f"Control Center: http://{settings.host}:{settings.port}  (API docs: /api/docs)", flush=True)
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_config=None,
                proxy_headers=False, access_log=False)
    return 0


def cmd_supervise(_args: argparse.Namespace) -> int:
    import signal
    import threading

    from factory.backend.core.logging import configure_logging
    from factory.backend.database.base import make_engine
    from factory.backend.workers.supervisor import Supervisor

    settings = get_settings()
    configure_logging(settings.logs_dir, settings.log_level, filename="supervisor.jsonl")
    stop = threading.Event()

    def _stop(_signum: int, _frame: object) -> None:
        stop.set()

    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), _stop)
    engine = make_engine(settings.db_url)
    try:
        print("Supervisor running. Press Ctrl+C to stop safely.", flush=True)
        Supervisor(settings, engine).run(stop)
    finally:
        engine.dispose()
    return 0


def cmd_worker(args: argparse.Namespace) -> int:
    from factory.backend.workers.runner import main as worker_main

    argv = ["--kind", args.kind]
    if args.max_jobs is not None:
        argv += ["--max-jobs", str(args.max_jobs)]
    if args.idle_exit is not None:
        argv += ["--idle-exit", str(args.idle_exit)]
    return worker_main(argv)


def _queue():
    from factory.backend.database.base import make_engine
    from factory.backend.jobs.queue import JobQueue

    settings = get_settings()
    engine = make_engine(settings.db_url)
    return engine, JobQueue(engine, lease_ttl_s=settings.lease_ttl_s)


def cmd_queue_status(_args: argparse.Namespace) -> int:
    from factory.backend.jobs.control import get_kill_switch
    from factory.backend.workers.gpu_lock import gpu_lock_status
    from factory.backend.workers.registry import live_workers

    engine, queue = _queue()
    try:
        switch = get_kill_switch(engine)
        print(f"kill switch: {'ENGAGED' if switch.get('engaged') else 'off'}"
              + (f" ({switch['reason']})" if switch.get("reason") else ""))
        counts = queue.counts()
        print("jobs:" if counts else "jobs: none")
        for resource_class, states in sorted(counts.items()):
            print(f"  {resource_class:<4} " + ", ".join(f"{k}={v}" for k, v in sorted(states.items())))
        workers = live_workers(engine)
        print(f"workers: {len(workers)}")
        for w in workers:
            print(f"  {w['kind']:<4} pid={w['pid']} {w['state']} job={w['current_job_id'] or '-'}")
        for lock in gpu_lock_status(engine):
            print(f"gpu lock {lock['lock_name']}: {lock['state']}"
                  + (f" pid={lock['pid']} job={lock['job_id']} stage={lock['stage']}" if lock["state"] == "LOCKED" else ""))
    finally:
        engine.dispose()
    return 0


def cmd_queue_diag(args: argparse.Namespace) -> int:
    from factory.backend.core.ids import new_ulid
    from factory.backend.jobs.queue import JobSpec
    from factory.backend.jobs.states import ResourceClass

    gpu = args.stage == "gpu_hold"
    spec = JobSpec(
        stage=f"diag.{args.stage}",
        resource_class=ResourceClass.GPU if gpu else ResourceClass.CPU,
        payload={"seconds": args.seconds, "error_class": args.error_class},
        idempotency_key=new_ulid(),            # diagnostics may repeat on purpose
        est_vram_mb=args.vram_mb if gpu else None,
        max_attempts=args.max_attempts,
    )
    engine, queue = _queue()
    try:
        print(f"Queued job {queue.enqueue(spec).job_id} ({spec.stage}, {spec.resource_class.value})")
    finally:
        engine.dispose()
    return 0


def cmd_queue_cancel(args: argparse.Namespace) -> int:
    engine, queue = _queue()
    try:
        done = queue.cancel(args.job_id, reason="cancelled from the command line")
    finally:
        engine.dispose()
    print("Cancelled." if done else "Job had already finished.")
    return 0


def cmd_queue_retry(args: argparse.Namespace) -> int:
    engine, queue = _queue()
    try:
        queue.requeue(args.job_id)
    finally:
        engine.dispose()
    print("Queued again.")
    return 0


def cmd_kill_switch(args: argparse.Namespace) -> int:
    from factory.backend.database.base import make_engine
    from factory.backend.jobs.control import get_kill_switch, set_kill_switch

    engine = make_engine(get_settings().db_url)
    try:
        if args.action != "status":
            set_kill_switch(engine, args.action == "on", actor="cli", reason=args.reason,
                            cancel_active=args.cancel_active)
        state = get_kill_switch(engine)
    finally:
        engine.dispose()
    print(f"kill switch: {'ENGAGED' if state.get('engaged') else 'off'}"
          + (" (running workers will be terminated)" if state.get("cancel_active") else ""))
    return 0


def cmd_recover(_args: argparse.Namespace) -> int:
    from factory.backend.database.base import make_engine
    from factory.backend.workers.recovery import recover

    settings = get_settings()
    engine = make_engine(settings.db_url)
    try:
        report = recover(settings, engine, remove_tmp=True)
    finally:
        engine.dispose()
    print(f"dead workers: {len(report.dead_workers)}, reclaimed jobs: {len(report.reclaimed_jobs)}, "
          f"hung GPU owners: {len(report.hung_gpu_owners)}, temp files removed: {report.tmp_files_removed}")
    return 0


def cmd_ui_build(_args: argparse.Namespace) -> int:
    """Install the locked frontend packages and build the web UI into frontend/dist."""
    frontend = get_settings().project_root / "frontend"
    npm = shutil.which("npm.cmd" if sys.platform == "win32" else "npm")
    if npm is None:
        print("npm not found. Install Node.js 20.19+ or 22.12+ (the audit found Node 24 on this laptop).")
        return 1
    for step in (["ci"], ["run", "build"]):
        code = subprocess.call([npm, *step], cwd=frontend)
        if code:
            return code
    print(f"Web UI built into {frontend / 'dist'}. Start it with: factory serve")
    return 0


def _key_provider(args: argparse.Namespace) -> str | None:
    """The configured provider instance the key belongs to, or None (a message is printed) if there is none."""
    from factory.backend.ai.roles import RoutingError, load_routing_file

    try:
        routing = load_routing_file(get_settings().configs_dir)
    except RoutingError as exc:
        print(f"Refused: {exc}")
        return None
    provider = args.provider
    config = routing.providers.get(provider)
    if config is None or config.kind == "mock":
        print(f"No provider instance with a key called {provider!r}. Configured: "
              f"{', '.join(sorted(p for p, c in routing.providers.items() if c.kind != 'mock'))}")
        return None
    return provider


def cmd_ai_set_key(args: argparse.Namespace) -> int:
    """Store a provider instance's API key in Windows Credential Manager. It is typed, never echoed."""
    import getpass

    from factory.backend.ai.providers import store_credential

    provider = _key_provider(args)
    if provider is None:
        return 2
    secret = getpass.getpass(f"API key for {provider} (input hidden): ").strip()
    if not secret:
        print("Nothing stored.")
        return 1
    store_credential(provider, secret)
    del secret
    print("Key stored in Windows Credential Manager. It is never shown again, logged or written to files.")
    return 0


def cmd_ai_clear_key(args: argparse.Namespace) -> int:
    from factory.backend.ai.providers import delete_credential

    provider = _key_provider(args)
    if provider is None:
        return 2
    print("Key removed." if delete_credential(provider) else "No key was stored.")
    return 0


def cmd_ai_status(_args: argparse.Namespace) -> int:
    from factory.backend.ai.providers import AnyModelProvider
    from factory.backend.ai.roles import routing_view
    from factory.backend.database.base import make_engine

    settings = get_settings()
    status = AnyModelProvider(settings.anymodel_base_url).status()
    print(f"AnyModel  {status.state.value}  {status.base_url}\n  credential: {status.credential.value} — {status.detail}")
    engine = make_engine(settings.db_url)
    try:
        view = routing_view(engine, settings.configs_dir)
    finally:
        engine.dispose()
    for r in view["roles"]:
        print(f"  {r['role']:<17} {r['provider']}: {r['model']}{'  (changed)' if r['overridden'] else ''}")
    return 0


def cmd_ai_route(args: argparse.Namespace) -> int:
    """Point an AI role at a model (audited, actor "cli"); --default restores the file default."""
    from factory.backend.ai.roles import RoutingError, set_role_model
    from factory.backend.database.base import make_engine

    if args.default == (args.model is not None) or (args.default and args.provider):
        print("Give a model (optionally with --provider), or --default alone.")
        return 2
    settings = get_settings()
    engine = make_engine(settings.db_url)
    try:
        view = set_role_model(engine, settings.configs_dir, args.role, None if args.default else args.model,
                              actor="cli", provider=args.provider)
    except RoutingError as exc:
        print(f"Refused: {exc}")
        return 1
    finally:
        engine.dispose()
    row = next(r for r in view["roles"] if r["role"] == args.role)
    print(f"{row['role']} -> {row['provider']}: {row['model']}")
    return 0


def _usd_micros(value: str) -> int:
    from decimal import Decimal, InvalidOperation

    try:
        amount = Decimal(value) * 1_000_000
        if not amount.is_finite():
            raise InvalidOperation
    except InvalidOperation:
        raise SystemExit(f"not an amount in USD: {value!r}") from None
    if amount < 0 or amount != amount.to_integral_value():
        raise SystemExit(f"not an amount in USD with at most 6 decimals: {value!r}")
    return int(amount)


def cmd_ai_paid(args: argparse.Namespace) -> int:
    """Paid AI switch and caps (FA-BUDGET). Off by default; `on` uses the beta caps unless given."""
    from factory.backend.ai import budget
    from factory.backend.database.base import make_engine
    from factory.backend.services.integrations_service import BUDGET_TIME_ZONE, paid_ai

    settings = get_settings()
    engine = make_engine(settings.db_url)
    try:
        if args.action != "status":
            current = budget.read_policy(engine, BUDGET_TIME_ZONE)
            enabled = args.action == "on"
            daily = _usd_micros(args.daily_usd) if args.daily_usd is not None else (
                budget.BETA_DAILY.amount_micros if enabled and current.daily_cap.amount_micros == 0
                else current.daily_cap.amount_micros)
            monthly = _usd_micros(args.monthly_usd) if args.monthly_usd is not None else (
                budget.BETA_MONTHLY.amount_micros if enabled and current.monthly_cap.amount_micros == 0
                else current.monthly_cap.amount_micros)
            try:
                budget.set_paid_ai(engine, enabled=enabled, daily_cap_micros=daily, monthly_cap_micros=monthly,
                                   actor="cli", time_zone=BUDGET_TIME_ZONE)
            except ValueError as exc:
                print(f"Refused: {exc}")
                return 1
        view = paid_ai(engine)
    finally:
        engine.dispose()
    pol, use = view["policy"], view["usage"]
    print(f"Paid AI: {'ON' if pol['enabled'] else 'OFF'}  "
          f"caps {_money_text(pol['daily_cap'])}/day, {_money_text(pol['monthly_cap'])}/month ({pol['time_zone']})")
    print(f"Held today: {_money_text(use['today'])}  this month: {_money_text(use['this_month'])}")
    return 0


def _money_text(money: dict[str, Any]) -> str:
    """Exact decimal text of a public Money dict (int micros, never a float)."""
    micros = int(money["amount_micros"])
    sign = "-" if micros < 0 else ""
    units, frac = divmod(abs(micros), 1_000_000)
    return f"{sign}{units}.{frac:06d}".rstrip("0").rstrip(".") + f" {money['currency']}"


def cmd_youtube_set_key(_args: argparse.Namespace) -> int:
    """Store the YouTube Data API key in Windows Credential Manager. It is typed, never echoed."""
    import getpass

    from factory.backend.ai.providers import store_credential
    from factory.backend.discovery.youtube import CREDENTIAL_ID

    secret = getpass.getpass("YouTube Data API key (input hidden): ").strip()
    if not secret:
        print("Nothing stored.")
        return 1
    store_credential(CREDENTIAL_ID, secret)
    del secret
    print("Key stored in Windows Credential Manager. It is never shown again, logged or written to files.")
    return 0


def cmd_youtube_clear_key(_args: argparse.Namespace) -> int:
    from factory.backend.ai.providers import delete_credential
    from factory.backend.discovery.youtube import CREDENTIAL_ID

    print("Key removed." if delete_credential(CREDENTIAL_ID) else "No key was stored.")
    return 0


def cmd_youtube_status(_args: argparse.Namespace) -> int:
    from factory.backend.database.base import make_engine
    from factory.backend.discovery.service import youtube_status

    settings = get_settings()
    engine = make_engine(settings.db_url)
    try:
        view = youtube_status(engine, settings)
    finally:
        engine.dispose()
    print(f"YouTube Data API  credential: {view['credential']}  data: {view['data_origin']}")
    quota = view["quota"]
    print(f"  quota day {quota['quota_day']} ({quota['time_zone']}), facts {quota['facts_version']}")
    for name, b in quota["buckets"].items():
        flag = "  PROVIDER SAID EXHAUSTED" if b["provider_exhausted"] else ""
        print(f"  {name:<8} used {b['used']} of {b['factory_allowance']} {b['unit']} "
              f"(Google default {b['google_default']}){flag}")
    print(f"  search calls promised to active profiles: {view['allocated_active']} of {view['factory_allowance']}")
    return 0


def cmd_discovery_retention(args: argparse.Namespace) -> int:
    """Purge third-party YouTube data that is due (spec §29A). --dry-run only counts."""
    from factory.backend.database.base import make_engine
    from factory.backend.discovery import retention
    from factory.backend.discovery.config import youtube_config

    settings = get_settings()
    engine = make_engine(settings.db_url)
    try:
        cfg = youtube_config(settings.configs_dir)
        result = retention.due_counts(engine, cfg) if args.dry_run else retention.purge(engine, cfg, actor="cli")
    finally:
        engine.dispose()
    print(json.dumps(result, indent=2))
    return 0


def cmd_asr_prepare_model(args: argparse.Namespace) -> int:
    """Prepare a pinned ASR model in the local model store (the only writer of it; workers never download)."""
    from factory.backend.asr import prepare_model
    from factory.backend.asr.backend import AsrError
    from factory.backend.asr.config import asr_config

    settings = get_settings()
    models = asr_config(settings.configs_dir).models
    if args.role not in models:
        print(f"unknown model role {args.role!r}; configs/asr.toml pins: {', '.join(sorted(models))}", file=sys.stderr)
        return 2
    try:
        if args.from_dir:
            result = prepare_model.prepare_from_dir(args.role, models[args.role], settings.asr_models_dir,
                                                    Path(args.from_dir))
        else:
            result = prepare_model.prepare_from_hub(args.role, models[args.role], settings.asr_models_dir)
    except (AsrError, OSError) as exc:
        code = getattr(exc, "code", type(exc).__name__)
        print(f"prepare-model {args.role}: {code}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"status": result.status, "directory": str(result.model.directory),
                      **result.model.identity()}, indent=2))
    return 0


def cmd_asr_probe(_args: argparse.Namespace) -> int:
    """Run the GPU readiness probe once, exactly as the supervisor does, and print its record. Nothing is stored."""
    from factory.backend.workers.gpu_probe import child_command, run_probe
    from factory.backend.workers.supervisor import worker_env

    settings = get_settings()
    if not settings.gpu_enabled:
        print("the GPU is disabled by configuration (FACTORY_GPU_ENABLED=false); no probe runs", file=sys.stderr)
        return 1
    result = run_probe(child_command(), timeout_s=settings.gpu_probe_timeout_s, env=worker_env(settings),
                       cwd=settings.project_root)
    print(json.dumps({**result.record, "skipped": result.skipped}, indent=2))
    return 0 if result.ok else 1


def cmd_test(args: argparse.Namespace) -> int:
    root = get_settings().project_root
    return subprocess.call([sys.executable, "-m", "pytest", *args.pytest_args], cwd=root)


def cmd_private_session(args: argparse.Namespace) -> int:
    import webbrowser
    from contextlib import nullcontext
    from functools import partial

    import httpx
    from factory.backend.database.base import make_engine
    from factory.backend.discovery.config import youtube_config
    from factory.backend.discovery.quota import QuotaRefused
    from factory.backend.review.service import ReviewError
    from factory.backend.services.youtube_google import VerificationError
    from factory.backend.services.youtube_private_session import private_session
    from factory.backend.services.youtube_upload_credential import upload_desktop_consent

    settings = get_settings()
    engine = make_engine(settings.db_url)
    try:
        with args.confirmation.open("rb") as stream:
            data = stream.read(65537)
        if len(data) > 65536:
            raise ValueError("Confirmation too large")
        confirmation = json.loads(data)
        action = args.action or "check"
        connection = httpx.HTTPTransport(retries=0, trust_env=False) if action != "check" else nullcontext(None)
        with connection as transport:
            result = private_session(settings, engine, account=args.account, confirmation=confirmation,
                                     master_sha256=args.master_sha256, action=action, quota_config=youtube_config(settings.configs_dir),
                                     transport=transport, consent=partial(upload_desktop_consent, opener=webbrowser.open))
        print(json.dumps(result, ensure_ascii=False))
        return 0 if action == "check" or result["state"] in ("COMPLETED", "REMOTE_VIDEO_FOUND") else 2
    except (ReviewError, VerificationError, QuotaRefused) as exc:
        print(exc.code, file=sys.stderr)
        return 2
    except (ValueError, OSError):
        print("PRIVATE_SESSION_INPUT_OR_STORAGE_UNAVAILABLE", file=sys.stderr)
        return 2
    finally:
        engine.dispose()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="factory", description="AI Content Factory")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    from factory.x_pilot_cli import register as register_x_pilot

    register_x_pilot(sub)

    p = sub.add_parser("doctor", help="check the machine and the installation")
    p.add_argument("--quick", action="store_true", help="skip FFmpeg runtime tests")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("init", help="create data folders, copy FFmpeg, migrate and seed")
    p.add_argument("--ffmpeg-from", metavar="DIR", help="folder containing ffmpeg.exe to copy into tools\\ffmpeg\\bin")
    p.set_defaults(func=cmd_init)

    db = sub.add_parser("db", help="database commands").add_subparsers(dest="db_command", required=True)
    db.add_parser("upgrade", help="apply migrations (backs up first)").set_defaults(func=cmd_db_upgrade)
    db.add_parser("status", help="show migration status").set_defaults(func=cmd_db_status)
    db.add_parser("seed", help="load configs/ into the database (idempotent)").set_defaults(func=cmd_db_seed)

    cfg = sub.add_parser("config", help="configuration commands").add_subparsers(dest="config_command", required=True)
    p = cfg.add_parser("show", help="print the effective config for an account")
    p.add_argument("account")
    p.add_argument("--category")
    p.add_argument("--campaign")
    p.add_argument("--freeze", action="store_true", help="also store it as an immutable snapshot")
    p.set_defaults(func=cmd_config_show)

    sub.add_parser("serve", help="start the Control Center (API + web UI) on 127.0.0.1").set_defaults(func=cmd_serve)
    ai = sub.add_parser("ai", help="AI gateway and role routing").add_subparsers(dest="ai_command", required=True)
    p = ai.add_parser("set-key", help="store a provider instance's API key in Windows Credential Manager")
    p.add_argument("--provider", default="anymodel", help="provider instance (default: anymodel)")
    p.set_defaults(func=cmd_ai_set_key)
    p = ai.add_parser("clear-key", help="remove a provider instance's stored API key")
    p.add_argument("--provider", default="anymodel", help="provider instance (default: anymodel)")
    p.set_defaults(func=cmd_ai_clear_key)
    ai.add_parser("status", help="gateway credential state and role routing").set_defaults(func=cmd_ai_status)
    p = ai.add_parser("route", help="point an AI role at a model (audited)")
    p.add_argument("role")
    p.add_argument("model", nargs="?")
    p.add_argument("--provider", help="provider instance (default: the gateway)")
    p.add_argument("--default", action="store_true", help="restore the default from configs/ai_routing.toml")
    p.set_defaults(func=cmd_ai_route)
    p = ai.add_parser("paid", help="paid AI switch and caps in USD (audited; off by default)")
    p.add_argument("action", choices=["status", "on", "off"])
    p.add_argument("--daily-usd")
    p.add_argument("--monthly-usd")
    p.set_defaults(func=cmd_ai_paid)
    yt = sub.add_parser("youtube", help="YouTube Data API key and quota").add_subparsers(dest="youtube_command",
                                                                                         required=True)
    yt.add_parser("set-key", help="store the YouTube Data API key in Windows Credential Manager").set_defaults(
        func=cmd_youtube_set_key)
    yt.add_parser("clear-key", help="remove the stored YouTube Data API key").set_defaults(func=cmd_youtube_clear_key)
    yt.add_parser("status", help="credential state and today's quota").set_defaults(func=cmd_youtube_status)
    private = yt.add_parser("private-session", help="check one confirmed private package locally")
    private.add_argument("--account", required=True)
    private.add_argument("--confirmation", required=True, type=Path, help="JSON returned by Review package confirmation")
    private.add_argument("--master-sha256", required=True)
    actions = private.add_mutually_exclusive_group()
    actions.add_argument("--send-one-private", dest="action", action="store_const", const="send",
                         help="request Google consent and submit this exact private package once")
    actions.add_argument("--resume-original", dest="action", action="store_const", const="resume",
                         help="request consent and check the original uncertain session before continuing")
    private.set_defaults(func=cmd_private_session)
    disc = sub.add_parser("discovery", help="Discovery maintenance").add_subparsers(dest="discovery_command",
                                                                                   required=True)
    p = disc.add_parser("retention", help="purge third-party YouTube data that is due (30 days)")
    p.add_argument("--dry-run", action="store_true", help="only count what is due")
    p.set_defaults(func=cmd_discovery_retention)
    asr = sub.add_parser("asr", help="ASR models and the GPU readiness probe").add_subparsers(dest="asr_command",
                                                                                            required=True)
    p = asr.add_parser("prepare-model", help="verify and install a pinned model (configs/asr.toml) into data\\models")
    p.add_argument("role", help="model role, e.g. small or turbo")
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--from-dir", metavar="DIR", help="import the pinned files from a downloaded directory")
    source.add_argument("--download", action="store_true",
                        help="fetch the pinned files of the pinned revision from the Hugging Face Hub")
    p.set_defaults(func=cmd_asr_prepare_model)
    asr.add_parser("probe", help="run the GPU readiness probe once and print its record (never stored)").set_defaults(
        func=cmd_asr_probe)
    ui = sub.add_parser("ui", help="web UI commands").add_subparsers(dest="ui_command", required=True)
    ui.add_parser("build", help="npm ci + build the web UI into frontend/dist").set_defaults(func=cmd_ui_build)

    sub.add_parser("supervise", help="start the worker supervisor (Ctrl+C stops it safely)").set_defaults(
        func=cmd_supervise)

    p = sub.add_parser("worker", help="run one worker in this console (debugging)")
    p.add_argument("--kind", required=True, choices=["CPU", "GPU", "NET", "PUB", "AI"])
    p.add_argument("--max-jobs", type=int)
    p.add_argument("--idle-exit", type=float)
    p.set_defaults(func=cmd_worker)

    q = sub.add_parser("queue", help="job queue commands").add_subparsers(dest="queue_command", required=True)
    q.add_parser("status", help="jobs by state, workers, GPU lock, kill switch").set_defaults(func=cmd_queue_status)
    p = q.add_parser("diag", help="queue a diagnostic job")
    p.add_argument("stage", choices=["noop", "sleep", "fail", "spawn_child", "gpu_hold"])
    p.add_argument("--seconds", type=float, default=5.0)
    p.add_argument("--error-class", choices=["TRANSIENT", "PERMANENT"], default="PERMANENT")
    p.add_argument("--vram-mb", type=int, default=0)
    p.add_argument("--max-attempts", type=int, default=3)
    p.set_defaults(func=cmd_queue_diag)
    p = q.add_parser("cancel", help="cancel a job")
    p.add_argument("job_id")
    p.set_defaults(func=cmd_queue_cancel)
    p = q.add_parser("retry", help="queue a FAILED / DEAD_LETTER job again")
    p.add_argument("job_id")
    p.set_defaults(func=cmd_queue_retry)

    p = sub.add_parser("compare-encodes", help="measure aligned BT.709 SDR video encodes with libvmaf")
    p.add_argument("reference", type=Path)
    p.add_argument("candidate", type=Path)
    p.add_argument("--model", type=Path, required=True, help="local pinned Netflix vmaf_v0.6.1.json")
    p.set_defaults(func=cmd_compare_encodes)

    p = sub.add_parser("kill-switch", help="STOP ALL: block new leases (spec §148)")
    p.add_argument("action", choices=["on", "off", "status"])
    p.add_argument("--reason")
    p.add_argument("--cancel-active", action="store_true", help="also terminate running workers")
    p.set_defaults(func=cmd_kill_switch)

    sub.add_parser("recover", help="run crash recovery now").set_defaults(func=cmd_recover)

    p = sub.add_parser("comfy-status", help="check a saved shot attempt on the local ComfyUI service")
    p.add_argument("request", type=Path, help="JSON downloaded from the saved scene in Creative Library")
    p.add_argument("--port", type=int, default=8188, help="local ComfyUI port (default: 8188)")
    p.set_defaults(func=cmd_comfy_status)

    p = sub.add_parser("creative-cut", help="assemble a local 15-second cut from pinned, permitted visual references")
    p.add_argument("--account", required=True, help="the owning Factory account slug")
    p.add_argument("--packet", required=True, help="production JSON exported from the daily brief")
    p.add_argument("--shot", required=True, action="append", help="reference SHA-256, once per scene in order")
    p.add_argument("--push-in-shot", type=int, action="append", default=[],
                   help="apply a centered 1.25x zoom to this numbered still-image shot (repeatable)")
    p.add_argument("--narration", help="SHA-256 of a separate account-owned PCM WAV recording, up to 15 seconds")
    p.add_argument("--narration-rights", choices=["OWN", "LICENSED"], help="rights in the separate narration")
    p.add_argument("--narration-evidence", help="reference to permission to edit this recording and performance")
    p.add_argument("--out", required=True, help="a new directory for the finished MP4 and its receipt")
    p.set_defaults(func=cmd_creative_cut)

    p = sub.add_parser("export-timeline", help="export a completed reference cut as a portable editing project")
    p.add_argument("--cut", type=Path, required=True, help="directory containing receipt.json and reference-cut.mp4")
    p.add_argument("--out", type=Path, required=True, help="new .otioz project file")
    p.set_defaults(func=cmd_export_timeline)

    p = sub.add_parser("unpack-timeline", help="prepare a Factory OTIOZ for a local desktop editor")
    p.add_argument("--bundle", type=Path, required=True, help="Factory .otioz project file")
    p.add_argument("--out", type=Path, required=True, help="new directory for the editor timeline and media")
    p.set_defaults(func=cmd_unpack_timeline)

    p = sub.add_parser("relink-timeline", help="rebind original-audio OTIO media after moving an extracted project")
    p.add_argument("--timeline", type=Path, required=True, help=".otio beside factory-media.json and the media directory")
    p.add_argument("--out", type=Path, required=True, help="new .otio file with verified local references")
    p.set_defaults(func=cmd_relink_timeline)

    p = sub.add_parser("fetch-replicate-video", help="save a completed prediction as a local Daily take (read only)")
    p.add_argument("--prediction", required=True, help="existing Replicate prediction ID")
    p.add_argument("--model", required=True, help="expected owner/model")
    p.add_argument("--out", type=Path, required=True, help="new .mp4 path for manual import")
    p.set_defaults(func=cmd_fetch_replicate_video)

    p = sub.add_parser("check-timeline-profile", help="show the Daily picture profile or check an editor MP4")
    p.add_argument("--project", type=Path, required=True, help="directory containing factory-media.json and media")
    p.add_argument("--render", type=Path, help="optional rendered MP4 to compare with the bundled video")
    p.set_defaults(func=cmd_check_timeline_profile)

    p = sub.add_parser("test", help="run the test suite")
    p.add_argument("pytest_args", nargs=argparse.REMAINDER)
    p.set_defaults(func=cmd_test)
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["test"]:
        # Pass everything after `test` straight to pytest (e.g. `factory test -k resolver`).
        return cmd_test(argparse.Namespace(pytest_args=argv[1:]))
    args = build_parser().parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
