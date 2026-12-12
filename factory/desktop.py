"""A local Windows workbench for a prepared checkout. No installer or autostart."""

from __future__ import annotations

import os
import socket
import sys
import threading
import webbrowser
from contextlib import contextmanager
from pathlib import Path

from factory.backend.settings import PROJECT_ROOT, Settings

HOST = "127.0.0.1"
PORT = 4771
URL = f"http://{HOST}:{PORT}/"


def local_settings(root: Path) -> Settings:
    # Never point the preview at an existing operator DB, even via .env.
    data = root / "data" / "desktop-local"
    return Settings(
        _env_file=data / "tools.env", project_root=root, configs_dir=root / "configs",
        data_dir=data, host=HOST, port=PORT, cpu_workers=1, gpu_enabled=False,
        ai_workers=0, net_workers=0, pub_workers=0, ai_mock_enabled=False, socpublic_enabled=False,
    )


@contextmanager
def reserve(settings: Settings):
    # Bind before opening SQLite. A second click must never start another supervisor.
    with socket.socket() as sock:
        if sys.platform == "win32":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind((settings.host, settings.port))
        yield sock


def prepare(settings: Settings) -> None:
    from sqlalchemy import select

    from factory.backend.database.base import make_engine, make_session_factory
    from factory.backend.database.migrate import upgrade
    from factory.backend.database.models import Account
    from factory.backend.services.config_service import seed_from_files

    if not (settings.project_root / "frontend/dist/index.html").is_file():
        raise FileNotFoundError("frontend/dist/index.html")
    settings.ensure_dirs()
    upgrade(settings.db_url, settings.db_path, settings.backups_dir)
    engine = make_engine(settings.db_url)
    try:
        with make_session_factory(engine).begin() as session:
            if session.scalar(select(Account.id).limit(1)) is None:
                seed_from_files(session, settings.configs_dir)
    finally:
        engine.dispose()


def serve(settings: Settings, sock: socket.socket, stop: threading.Event,
          ready: threading.Event) -> None:
    import uvicorn

    from factory.backend.api.app import create_app
    from factory.backend.core.logging import configure_logging, get_logger
    from factory.backend.database.base import make_engine
    from factory.backend.workers.supervisor import Supervisor

    prepare(settings)
    configure_logging(settings.logs_dir, settings.log_level, filename="desktop.jsonl")
    engine = make_engine(settings.db_url)
    try:
        supervisor = Supervisor(settings, engine)
        server = uvicorn.Server(uvicorn.Config(
            create_app(settings), host=settings.host, port=settings.port,
            log_config=None, access_log=False, timeout_graceful_shutdown=30,
        ))
        # Keep the original reservation until the supervisor has drained all workers.
        api = threading.Thread(target=lambda: server.run(sockets=[sock.dup()]), name="factory-api")
        supervisor.start()
        try:
            supervisor.tick()
            api.start()
            while api.is_alive() and not stop.wait(0.1):
                if server.started:
                    ready.set()
                    if stop.wait(settings.supervisor_tick_s):
                        break
                    supervisor.tick()
        finally:
            ready.clear()
            server.should_exit = True
            if api.ident is not None:
                api.join()
            supervisor.shutdown()
            get_logger(__name__).info("desktop.stopped")
    finally:
        engine.dispose()


def main() -> None:
    import tkinter as tk
    from tkinter import messagebox, ttk

    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    if sys.stdout is None:
        sys.stdout = sys.stderr
    root = tk.Tk()
    root.title("AI Content Factory · Local")
    panel = ttk.Frame(root, padding=20)
    panel.pack(fill="both", expand=True)
    state = tk.StringVar(value="Подготовка локальной студии…")
    ttk.Label(panel, textvariable=state).pack(anchor="w")
    ttk.Label(panel, text="Локальный монтаж и Review · CPU · без публикации").pack(pady=8)
    stop, ready = threading.Event(), threading.Event()
    error: list[str] = []

    def run() -> None:
        try:
            settings = local_settings(PROJECT_ROOT)
            with reserve(settings) as sock:
                serve(settings, sock, stop, ready)
        except FileNotFoundError:
            error.append("Не найдены файлы сборки. Откройте подготовленную копию Factory.")
        except OSError as exc:
            if getattr(exc, "winerror", None) in {10048, 10013}:
                error.append("Порт студии занят. Проверьте уже открытое окно Factory.")
            else:
                error.append("Проверьте доступ к файлам студии и свободное место.")
        except Exception as exc:
            error.append("Не удалось запустить студию. Проверьте сборку и локальные инструменты. "
                         f"({type(exc).__name__})")

    def close() -> None:
        state.set("Завершение работы…")
        launch.configure(state="disabled")
        finish.configure(state="disabled")
        stop.set()

    def poll() -> None:
        if not worker.is_alive():
            if error or not stop.is_set():
                messagebox.showerror("AI Content Factory", error[0] if error else
                                     "Сервис недоступен. Проверьте журнал desktop.jsonl.", parent=root)
            root.destroy()
            return
        if ready.is_set() and not stop.is_set():
            state.set(f"Студия готова · {URL}")
            launch.configure(state="normal")
        root.after(200, poll)

    launch = ttk.Button(panel, text="Открыть Factory", state="disabled",
                        command=lambda: webbrowser.open(URL))
    launch.pack(fill="x", pady=4)
    finish = ttk.Button(panel, text="Остановить и закрыть", command=close)
    finish.pack(fill="x", pady=4)
    root.protocol("WM_DELETE_WINDOW", close)
    worker = threading.Thread(target=run, name="factory-supervisor")
    worker.start()
    poll()
    root.mainloop()


if __name__ == "__main__":
    main()
