"""Local-only transfer of an exported Daily edit. No filesystem routes on the web server."""
from __future__ import annotations

import os
import threading
from concurrent.futures import Future
from dataclasses import dataclass
from pathlib import Path

from factory.backend.core import ffmpeg
from factory.backend.creative import edit_timeline as edit


@dataclass(frozen=True)
class Project:
    timeline: Path
    profile: str | None


def _local(path: Path) -> Path:
    if not path.is_absolute() or path.as_posix().startswith("//"):
        raise ValueError("Select a local path.")
    resolved = path.resolve(strict=True)
    if resolved.as_posix().startswith("//"):
        raise ValueError("Select a local path.")
    return resolved


def _unused(parent: Path, stem: str, suffix: str = "") -> Path:
    for number in range(1, 1001):
        extra = "" if number == 1 else f" ({number})"
        path = parent / f"{stem}{extra}{suffix}"
        if not path.exists() and not path.is_symlink():
            return path
    raise FileExistsError("Choose another destination.")


def transfer(source: Path, parent: Path | None, tools: ffmpeg.FFmpegTools) -> Project:
    """Extract or copy into a new directory, or relink beside the selected timeline."""
    source = _local(source)
    if source.suffix.lower() not in (".otioz", ".otio") or not source.is_file():
        raise ValueError("Select a Factory edit.")
    if parent is not None:
        destination = _unused(_local(parent), "Daily - " + source.stem[:48].rstrip(". "))
        if source.suffix.lower() == ".otioz":
            timeline = edit.unpack_timeline(source, destination)
        else:
            timeline = edit.copy_timeline(source, destination)
    else:
        timeline = _unused(source.parent, "edit-relinked", ".otio")
        edit.relink_timeline(source, timeline)

    # Legacy mix-only archives can be unpacked but have no verified sources.
    if not (timeline.parent / "factory-media.json").is_file():
        return Project(timeline, None)
    try:
        profile = edit.check_timeline_profile(timeline.parent, tools)
    except (OSError, ValueError, RuntimeError):
        # The file operation has already completed. Do not lose the new path
        # or describe a failed probe as a successful profile comparison.
        return Project(timeline, None)
    return Project(timeline, profile)


def _label(profile: str) -> str:
    return profile.replace(" at ", " · ").replace(" fps (progressive, square pixels)", " кадр/с · прогрессивная · пиксель 1:1")


def show_transfer(root, candidates: list[Path]) -> None:
    import tkinter as tk
    from tkinter import filedialog, ttk

    win = tk.Toplevel(root)
    win.title("Перенос монтажа · OTIOZ")
    win.transient(root)
    panel = ttk.Frame(win, padding=18)
    panel.pack(fill="both", expand=True)
    panel.columnconfigure(0, weight=1)
    tools = ffmpeg.locate(candidates)
    current: Project | None = None
    busy = False
    path = tk.StringVar()
    profile = tk.StringVar()
    status = tk.StringVar(value="Выберите архив Daily или файл OTIO в перемещённой папке project.")

    def controls() -> None:
        enabled = not busy and current is not None
        for button in (unpack, relink):
            button.configure(state="disabled" if busy else "normal")
        for button in (copy, compare):
            button.configure(state="normal" if enabled and current.profile else "disabled")
        reveal.configure(state="normal" if enabled else "disabled")
        close.configure(state="disabled" if busy else "normal")

    def finish() -> None:
        if not busy:
            win.destroy()

    def run(action, message: str, *, checking: bool = False) -> None:
        nonlocal busy, current
        if busy:
            return
        busy = True
        if not checking:
            current = None
            path.set("")
            profile.set("")
        controls()
        status.set(message)
        bar.start(16)
        result = Future()

        def work():
            try:
                result.set_result(action())
            except Exception as exc:
                result.set_exception(exc)

        def poll():
            nonlocal current, busy
            if not result.done():
                win.after(100, poll)
                return
            bar.stop()
            busy = False
            try:
                value = result.result()
                if checking:
                    status.set("Профиль MP4 совпадает. Отдельно проверьте порядок сцен и звук.")
                else:
                    current = value
                    path.set(str(current.timeline))
                    location.xview_moveto(1)
                    if current.profile:
                        profile.set(_label(current.profile))
                        status.set("Готово. Импортируйте указанный файл через OpenTimelineIO Import. "
                                   "Проверьте профиль проекта в Kdenlive до монтажа.")
                    elif (current.timeline.parent / "factory-media.json").is_file():
                        status.set("Файл создан, но профиль не подтверждён. Проверьте исходные MP4, WAV и ffprobe "
                                   "перед импортом.")
                    else:
                        status.set("Архив с готовым миксом распакован. Для переноса и проверки профиля "
                                   "скачайте в Daily OTIOZ с отдельными дорожками или видео по сценам.")
            except edit.ProfileMismatch as exc:
                status.set(f"Профиль MP4 отличается. Получено {_label(exc.actual)}. "
                           "Сверьте настройки проекта и экспорта с профилем выше.")
            except FileExistsError:
                status.set("Папка или файл уже заняты. Повторите выбор. Исходные файлы сохранены.")
            except PermissionError:
                status.set("Нет доступа к файлу или папке. Проверьте права и выберите доступную папку.")
            except FileNotFoundError:
                status.set("Не найден файл. Проверьте, что OTIO, factory-media.json и папка media находятся рядом.")
            except OSError:
                status.set("Не удалось прочитать или записать проект. Проверьте доступ, длину пути и место на диске.")
            except Exception:
                status.set("Не удалось проверить MP4 или исходные материалы. Проверьте формат и целостность файлов."
                           if checking else "Проект не прошёл проверку. Используйте архив Factory или верните "
                           "исходные файлы media, OTIO и factory-media.json в папку project.")
            controls()

        threading.Thread(target=work, name="local-otio", daemon=False).start()
        win.after(100, poll)

    def select(archive: bool) -> None:
        choice = filedialog.askopenfilename(parent=win,
            title="Выберите архив Daily" if archive else "Выберите OTIO в перемещённой папке project",
            filetypes=[("Daily OTIOZ", "*.otioz")] if archive else [("OpenTimelineIO", "*.otio")])
        if not choice:
            return
        if archive:
            save(Path(choice))
        else:
            run(lambda: transfer(Path(choice), None, tools), "Проверяем медиа и обновляем пути в новом OTIO…")

    def save(source: Path) -> None:
        parent = filedialog.askdirectory(parent=win, mustexist=True, title="Где создать новую папку проекта?")
        if parent:
            run(lambda: transfer(source, Path(parent), tools), "Подготавливаем проект и сверяем файлы…")

    def verify() -> None:
        render = filedialog.askopenfilename(parent=win, title="Выберите экспорт редактора", filetypes=[("Видео MP4", "*.mp4")])
        if render and current:
            project = current.timeline.parent
            run(lambda: edit.check_timeline_profile(project, tools, _local(Path(render))),
                "Сравниваем профиль MP4 с исходными видео…", checking=True)

    def show_folder() -> None:
        try:
            if current:
                folder = _local(current.timeline.parent)
                if not folder.is_dir():
                    raise FileNotFoundError
                os.startfile(str(folder), "explore")
        except OSError:
            status.set("Папка недоступна. Если вы переместили проект, перепривяжите OTIO по новому пути.")

    ttk.Label(panel, text="Монтаж из Daily", font="TkHeadingFont").grid(row=0, sticky="w")
    ttk.Label(panel, wraplength=545, text="Для Kdenlive скачайте OTIOZ с видео по сценам. "
              "Если папка уже перемещена, перепривяжите OTIO. Рядом появится новый файл.").grid(row=1, sticky="w", pady=6)
    actions = ttk.Frame(panel)
    actions.grid(row=2, sticky="ew", pady=(2, 14))
    unpack = ttk.Button(actions, text="Распаковать OTIOZ…", command=lambda: select(True))
    relink = ttk.Button(actions, text="Перепривязать OTIO…", command=lambda: select(False))
    unpack.pack(side="left", padx=(0, 8))
    relink.pack(side="left")
    ttk.Label(panel, text="Файл для импорта", font="TkHeadingFont").grid(row=3, sticky="w")
    location = ttk.Entry(panel, textvariable=path, state="readonly", width=72)
    location.grid(row=4, sticky="ew", pady=5)
    ttk.Label(panel, textvariable=profile).grid(row=5, sticky="w")
    output = ttk.Frame(panel)
    output.grid(row=6, sticky="ew", pady=10)
    reveal = ttk.Button(output, text="Открыть папку", command=show_folder)
    copy = ttk.Button(output, text="Перенести копию…", command=lambda: save(current.timeline))
    compare = ttk.Button(output, text="Сверить MP4…", command=verify)
    for button in (reveal, copy, compare):
        button.pack(side="left", padx=(0, 8))
    bar = ttk.Progressbar(panel, mode="indeterminate")
    bar.grid(row=7, sticky="ew")
    ttk.Label(panel, textvariable=status, wraplength=545, justify="left").grid(row=8, sticky="w", pady=8)
    close = ttk.Button(panel, text="Закрыть", command=finish)
    close.grid(row=9, sticky="e")
    win.protocol("WM_DELETE_WINDOW", finish)
    win.bind("<Escape>", lambda _: finish())
    controls()
    if not tools or not tools.ffprobe or not edit.available():
        for button in (unpack, relink):
            button.configure(state="disabled")
        status.set("Нужна сборка Factory с OpenTimelineIO и ffprobe. Выполните диагностику в Factory.exe.")
    win.grab_set()
    unpack.focus_set()
