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
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_config=None)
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

    sub.add_parser("serve", help="start the API on 127.0.0.1").set_defaults(func=cmd_serve)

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
