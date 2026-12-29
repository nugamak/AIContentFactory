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


def local_settings(root: Path, *, gpu_session: bool = False, comfy_port: int | None = None) -> Settings:
    if comfy_port is not None and (not gpu_session or type(comfy_port) is not int
                                   or not 1024 <= comfy_port <= 65535 or comfy_port == PORT):
        raise ValueError("Invalid local ComfyUI port")
    # Never point the preview at an existing operator DB, even via .env.
    portable = (root / "portable-v1").is_file()
    data = (root.parent if portable else root) / "data" / "desktop-local"
    settings = Settings(
        _env_file=data / "tools.env", project_root=root, configs_dir=root / "configs",
        **({"ffmpeg_dir": root / "tools/ffmpeg/bin"} if portable else {}),
        data_dir=data, host=HOST, port=PORT, ui_dev_port=0, cpu_workers=1, gpu_enabled=gpu_session,
        comfy_local_port=comfy_port, desktop_cycle_sha=None,
        ai_workers=0, net_workers=0, pub_workers=0, ai_mock_enabled=False, socpublic_enabled=False,
        meta_video_session=False, desktop_social_mock_only=False, desktop_discovery_only=False, desktop_replicate_only=False, media_generation_enabled=False,
    )
    try:
        folder = Path((data / "voice-folder.txt").read_text(encoding="utf-8"))
        if folder.is_absolute():
            settings.avatar_piper_models = folder
    except (OSError, ValueError):
        pass  # An optional model location must never prevent startup.
    return settings


def select_voice_folder(settings: Settings, model: Path) -> str:
    """Let the desktop owner choose data, never an executable or its trusted digest."""
    from factory.backend.avatar import piper_speech
    from factory.backend.core.atomic import write_atomic

    for profile, (stem, *_) in piper_speech.VOICES.items():
        if model.name == stem + ".onnx":
            candidate = settings.model_copy(update={"avatar_piper_models": model.parent})
            piper_speech.verified_paths(candidate, profile)
            write_atomic(settings.data_dir / "voice-folder.txt", str(model.parent).encode("utf-8"))
            return profile
    raise ValueError("Unsupported voice")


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
            log_config=None, proxy_headers=False, access_log=False, timeout_graceful_shutdown=30,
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


def session_settings(root: Path, args: list[str]) -> Settings:
    """Only the current launcher process opts in. A shortcut always starts in CPU mode."""
    if not args:
        return local_settings(root)
    if args == ["--muse-video"]:
        settings = local_settings(root)
        settings.net_workers = 1
        settings.meta_video_session = True
        return settings
    if args == ["--replicate"]:
        settings = local_settings(root)
        settings.net_workers = 1
        settings.desktop_replicate_only = True
        return settings
    if args == ["--discovery"]:
        settings = local_settings(root)
        settings.net_workers = 1
        settings.desktop_discovery_only = True
        return settings
    if len(args) == 2 and args[0] == "--local-cycle":
        from factory import local_cycle as cycle

        base, _ = cycle.read_profile(root, args[1])
        settings = local_settings(root, gpu_session=True, comfy_port=cycle.PORT)
        settings.desktop_cycle_sha = args[1]
        settings.avatar_piper_bin = base / cycle.PIPER
        settings.avatar_piper_sha256 = cycle.PIPER_SHA
        if not (settings.data_dir / "voice-folder.txt").is_file():
            settings.avatar_piper_models = base / cycle.VOICES
        return settings
    if args[0] != "--local-gpu" or len(args) > 2:
        raise ValueError("Unknown desktop mode")
    port = None
    if len(args) == 2:
        value = args[1]
        if not (value.isascii() and value.isdecimal() and len(value) <= 5):
            raise ValueError("Invalid local ComfyUI port")
        port = int(value)
    return local_settings(root, gpu_session=True, comfy_port=port)


def autopilot_settings(root: Path, *, discovery: bool, cycle_sha: str | None, social_mock: bool) -> Settings:
    """Only explicit native choices may widen this process's worker pools."""
    if type(discovery) is not bool or type(social_mock) is not bool or not (discovery or cycle_sha or social_mock):
        raise ValueError("Select at least one stage")
    settings = session_settings(root, ["--local-cycle", cycle_sha] if cycle_sha is not None else [])
    if discovery:
        settings.desktop_discovery_only = True
        settings.net_workers = 1
    if social_mock:
        settings.desktop_social_mock_only = True
        settings.pub_workers = 1
    return settings


def _speech_location(settings: Settings):
    from factory.backend.asr.config import asr_config
    from factory.backend.asr.models import model_dir

    pin = asr_config(settings.configs_dir).models["small"]
    return pin, model_dir(settings.asr_models_dir, "small", pin)


def prepare_speech(settings: Settings, source: Path | None) -> None:
    """Check the cached pin or import the owner's local copy. No download fallback."""
    from factory.backend.asr.models import validate_local_model
    from factory.backend.asr.prepare_model import prepare_from_dir

    pin, _ = _speech_location(settings)
    if source is not None:
        prepare_from_dir("small", pin, settings.asr_models_dir, source)
    else:
        validate_local_model("small", pin, settings.asr_models_dir)


def main() -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    if sys.stdout is None:
        sys.stdout = sys.stderr
    root = tk.Tk()
    root.title("KadrDeck · Local")
    if sys.platform == "win32":
        try:
            root.iconbitmap(default=str(PROJECT_ROOT / "frontend/dist/favicon.ico"))
        except tk.TclError:
            pass  # The source checkout may not have a built UI yet.
    panel = ttk.Frame(root, padding=20)
    panel.pack(fill="both", expand=True)
    state = tk.StringVar(value="Подготовка локальной студии…")
    ttk.Label(panel, textvariable=state).pack(anchor="w")
    mode = ttk.Label(panel, text="Проверка режима запуска…")
    mode.pack(pady=8)
    session = "Локальный монтаж и Review · CPU · без публикации"
    stop, ready = threading.Event(), threading.Event()
    error: list[str] = []

    options = None
    if sys.argv[1:2] == ["--autopilot"]:
        from factory.desktop_autopilot import choose

        if len(sys.argv) not in (2, 3):
            root.destroy()
            return
        options = choose(root, sys.argv[2] if len(sys.argv) == 3 else None)
        if options is None:
            root.destroy()
            return

    def current_settings():
        if options is not None:
            return autopilot_settings(PROJECT_ROOT, **options)
        return session_settings(PROJECT_ROOT, sys.argv[1:])

    speech_source = None
    generation_session = False
    if sys.argv[1:] == ["--muse-video"]:
        from factory.backend.services.studio_meta import PERMIT

        if not (local_settings(PROJECT_ROOT).data_dir / PERMIT).is_file():
            messagebox.showwarning("Meta Muse Video 2", "Нет разрешения на запрос. Откройте обычный ярлык Factory.",
                                   parent=root)
            root.destroy()
            return
        if not messagebox.askokcancel(
            "Meta Muse Video 2",
            "Разрешить сеанс Meta? Ранее подтверждённое задание может продолжиться сразу. "
            "За один ролик 15 с возможна плата около 1,20 USD. Публикация выключена.",
            parent=root, default="cancel",
        ):
            root.destroy()
            return
    if sys.argv[1:] == ["--replicate"]:
        from factory.backend.services.media_generation import PERMIT

        if (local_settings(PROJECT_ROOT).data_dir / PERMIT).is_file():
            generation_session = messagebox.askyesno(
                "Replicate · разрешённые сцены",
                "Включить также создание оплачиваемых дублей Wan по отдельному разрешению владельца? "
                "Могут продолжиться подтверждённые задания. Передаётся текст сцены. "
                "Оценка 0,05 USD за дубль. Нет — только получение уже созданных дублей.",
                parent=root, default="no")
    if sys.argv[1:] == ["--replicate"] and not generation_session:
        if not messagebox.askokcancel(
            "Replicate · один запуск",
            "Проверять существующие задания Replicate и получать готовые дубли? "
            "Продолжатся поставленные в очередь проверки всех аккаунтов. "
            "Новая генерация, сетевой поиск и публикация выключены.",
            parent=root, default="cancel",
        ):
            root.destroy()
            return
    if sys.argv[1:] == ["--discovery"] or (options and options["discovery"]):
        discovery = session_settings(PROJECT_ROOT, ["--discovery"])
        if not messagebox.askokcancel(
            "Discovery · один запуск",
            "Продолжить поиск по активным профилям всех аккаунтов и получение разрешённых оригиналов? "
            "Задания Replicate останутся в очереди. "
            "Поиск может использовать квоту YouTube. Платное ранжирование и публикация выключены.",
            parent=root, default="cancel",
        ):
            root.destroy()
            return
        if not _speech_location(discovery)[1].exists():
            location = filedialog.askdirectory(
                title="Выберите папку faster-whisper small с model.bin для проверки и копирования",
                parent=root, mustexist=True)
            if not location:
                root.destroy()
                return
            speech_source = Path(location)
        state.set("Проверяем локальную модель распознавания речи…")

    def run() -> None:
        nonlocal session
        try:
            os.environ.pop("FACTORY_DESKTOP_CYCLE_SHA", None)
            settings = current_settings()
            if settings.gpu_enabled:
                # The worker inherits this process. A blank port must stay disconnected.
                os.environ.pop("FACTORY_COMFY_LOCAL_PORT", None)
                os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
                endpoint = (f"ComfyUI 127.0.0.1:{settings.comfy_local_port}" if settings.comfy_local_port
                            else "без ComfyUI")
                if settings.desktop_cycle_sha:
                    endpoint = "Qwen + Wan по запросу + Piper"
                session = f"Локальная GPU · {endpoint} · без публикации"
            with reserve(settings) as sock:
                if settings.meta_video_session:
                    session = "Meta Muse Video 2 / one authorized request / no publishing"
                if settings.desktop_replicate_only:
                    session = "Replicate · проверка готовых дублей · CPU · без публикации"
                    if generation_session:
                        settings.media_generation_enabled = True
                        session = "Replicate · разрешённая генерация Wan · без публикации"
                if settings.desktop_discovery_only:
                    session = "Discovery · поиск и оригиналы · CPU · без публикации"
                    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
                    try:
                        import faster_whisper  # noqa: F401 - optional kit dependency

                        prepare_speech(settings, speech_source)
                    except Exception:
                        error.append("Не удалось проверить faster-whisper small. Нужна сборка с Discovery "
                                     "и полная папка модели из configs/asr.toml. Проверьте свободное место. "
                                     "Обычный запуск доступен без распознавания.")
                        return
                    if stop.is_set():
                        return
                if options:
                    labels = [title for key, title in (
                        ("discovery", "Discovery"), ("cycle_sha", "локальная GPU"),
                        ("social_mock", "имитация Social Hub")) if options[key]]
                    session = "Автопилот · " + " + ".join(labels) + " · без отправки"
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

    def open_originals() -> None:
        from factory.desktop_originals import show_originals

        show_originals(root, current_settings())

    def open_timeline() -> None:
        from factory.desktop_timeline import show_transfer

        show_transfer(root, current_settings().ffmpeg_candidates())

    def choose_voice() -> None:
        settings = current_settings()
        if not settings.avatar_piper_bin or not settings.avatar_piper_sha256:
            messagebox.showinfo("Piper", "В этой сборке нет настроенной программы Piper. "
                                "Используйте WAV или сборку с проверенным Piper.", parent=root)
            return
        selected = filedialog.askopenfilename(
            parent=root, title="Папка голосов · выберите модель Денис или Джо",
            filetypes=[("Piper ONNX", "*.onnx")],
        )
        if not selected:
            return
        try:
            select_voice_folder(settings, Path(selected))
        except (OSError, ValueError):
            messagebox.showerror("Piper", "Не удалось проверить версию Piper, модель или её JSON. "
                                 "Прежняя папка сохранена.", parent=root)
            return
        messagebox.showinfo("Piper", "Проверка пройдена. После перезапуска студия будет искать оба "
                            "голоса в новой папке. Проверьте их в разделе ИИ-провайдеров.", parent=root)

    def close() -> None:
        state.set("Завершение работы…")
        launch.configure(state="disabled")
        login.configure(state="disabled")
        voice.configure(state="disabled")
        originals.configure(state="disabled")
        timeline.configure(state="disabled")
        finish.configure(state="disabled")
        stop.set()

    def poll() -> None:
        if not worker.is_alive():
            if error or not stop.is_set():
                messagebox.showerror("KadrDeck", error[0] if error else
                                     "Сервис недоступен. Проверьте журнал desktop.jsonl.", parent=root)
            root.destroy()
            return
        if ready.is_set() and not stop.is_set():
            mode.configure(text=session)
            state.set(f"Студия готова · {URL}")
            launch.configure(state="normal")
            login.configure(state="normal")
            voice.configure(state="normal")
            originals.configure(state="normal")
            timeline.configure(state="normal")
        root.after(200, poll)

    launch = ttk.Button(panel, text="Открыть KadrDeck", state="disabled",
                        command=lambda: webbrowser.open(URL))
    launch.pack(fill="x", pady=4)
    timeline = ttk.Button(panel, text="Перенос монтажа · OTIOZ…", state="disabled", command=open_timeline)
    timeline.pack(fill="x", pady=4)
    originals = ttk.Button(panel, text="Discovery · оригинал для Shorts…", state="disabled", command=open_originals)
    originals.pack(fill="x", pady=4)
    login = ttk.Button(panel, text="Войти · тестовый кабинет", state="disabled",
                       command=lambda: webbrowser.open(URL + "access"))
    login.pack(fill="x", pady=4)
    voice = ttk.Button(panel, text="Выбрать папку голосов Piper…", state="disabled", command=choose_voice)
    voice.pack(fill="x", pady=4)
    finish = ttk.Button(panel, text="Остановить и закрыть", command=close)
    finish.pack(fill="x", pady=4)
    root.protocol("WM_DELETE_WINDOW", close)
    worker = threading.Thread(target=run, name="factory-supervisor")
    worker.start()
    poll()
    root.mainloop()


if __name__ == "__main__":
    main()
