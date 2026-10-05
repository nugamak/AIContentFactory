"""Command line entry point: `factory <command>` (via factory.cmd or `uv run factory`)."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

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
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_config=None)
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


def cmd_ai_set_key(_args: argparse.Namespace) -> int:
    """Store the AnyModel API key in Windows Credential Manager. It is typed, never echoed."""
    import getpass

    from factory.backend.ai.providers import AnyModelProvider, store_credential

    secret = getpass.getpass("AnyModel API key (input hidden): ").strip()
    if not secret:
        print("Nothing stored.")
        return 1
    store_credential(AnyModelProvider.id, secret)
    del secret
    print("Key stored in Windows Credential Manager. It is never shown again, logged or written to files.")
    return 0


def cmd_ai_clear_key(_args: argparse.Namespace) -> int:
    from factory.backend.ai.providers import AnyModelProvider, delete_credential

    print("Key removed." if delete_credential(AnyModelProvider.id) else "No key was stored.")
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
        print(f"  {r['role']:<17} {r['model']}{'  (changed)' if r['overridden'] else ''}")
    return 0


def cmd_test(args: argparse.Namespace) -> int:
    root = get_settings().project_root
    return subprocess.call([sys.executable, "-m", "pytest", *args.pytest_args], cwd=root)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="factory", description="AI Content Factory")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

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
    ai.add_parser("set-key", help="store the AnyModel API key in Windows Credential Manager").set_defaults(
        func=cmd_ai_set_key)
    ai.add_parser("clear-key", help="remove the stored AnyModel API key").set_defaults(func=cmd_ai_clear_key)
    ai.add_parser("status", help="gateway credential state and role routing").set_defaults(func=cmd_ai_status)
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

    p = sub.add_parser("kill-switch", help="STOP ALL: block new leases (spec §148)")
    p.add_argument("action", choices=["on", "off", "status"])
    p.add_argument("--reason")
    p.add_argument("--cancel-active", action="store_true", help="also terminate running workers")
    p.set_defaults(func=cmd_kill_switch)

    sub.add_parser("recover", help="run crash recovery now").set_defaults(func=cmd_recover)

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
