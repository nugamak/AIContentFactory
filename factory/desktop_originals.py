"""Trusted local grant editor. No URL submission through the browser."""
from datetime import timedelta

from factory.backend.core.ids import utcnow
from factory.backend.database.base import make_engine
from factory.backend.discovery import acquisition, original_grant


def show_originals(parent, settings):
    import tkinter as tk
    from tkinter import messagebox, ttk

    engine = make_engine(settings.db_url)
    try:
        matches = original_grant.choices(engine, settings)
    finally:
        engine.dispose()
    if not matches:
        messagebox.showinfo("Discovery", "Нет свежих результатов активных профилей. "
                            "Выполните поиск в Discovery и вернитесь сюда.", parent=parent)
        return
    window = tk.Toplevel(parent)
    window.title("Discovery · оригинал для Shorts")
    window.transient(parent)
    panel = ttk.Frame(window, padding=16)
    panel.pack(fill="both", expand=True)
    panel.columnconfigure(1, weight=1)
    ttk.Label(panel, text="Выберите аккаунт, профиль и точный ID из результатов Discovery.").grid(
        row=0, columnspan=2, sticky="w")
    selector = ttk.Combobox(panel, width=70, state="readonly", values=[
        f"{m.slug} · {m.external_id} · {m.name[:40]} v{m.revision} · {m.profile[-6:]}" for m in matches])
    selector.grid(row=1, columnspan=2, sticky="ew", pady=6)
    ttk.Label(panel, text="Сервер правообладателя должен отдавать /<SHA-256>.mp4 без паролей и редиректов."
              ).grid(row=2, columnspan=2, sticky="w")
    fields = {}
    labels = [
        ("origin", "Сервер https://… без пути", ""), ("sha256", "SHA-256 оригинала", ""),
        ("size", "Размер в байтах", ""), ("max_seconds", "Лимит исходника, сек.", "600"),
        ("rights_class", "Права", ""), ("basis", "Основание нарезки", ""),
        ("evidence", "Подтверждение прав", ""), ("expiry", "До (дата UTC, не включая)", ""),
        ("topic", "Слова темы (через пробел)", ""), ("low", "Минимум Shorts, сек.", "18"),
        ("high", "Максимум Shorts, сек.", "24")]
    for n, (key, label, default) in enumerate(labels, 3):
        ttk.Label(panel, text=label).grid(row=n, column=0, sticky="w", padx=(0, 10))
        if key == "rights_class":
            control = ttk.Combobox(panel, state="readonly",
                                   values=["OWN", "PARTNER", "LICENSED", "PUBLIC_DOMAIN", "CREATIVE_COMMONS"])
        else:
            control = ttk.Entry(panel, width=46)
            control.insert(0, (utcnow() + timedelta(days=1)).date().isoformat() if key == "expiry" else default)
        control.grid(row=n, column=1, sticky="ew", pady=2)
        fields[key] = control

    captions = tk.BooleanVar(master=window, value=False)
    ttk.Checkbutton(panel, text="Добавить субтитры из расшифровки в первый мастер Review",
                    variable=captions).grid(row=14, columnspan=2, sticky="w", pady=4)

    def submit():
        if selector.current() < 0:
            messagebox.showwarning("Discovery", "Выберите результат поиска.", parent=window)
            return
        match = matches[selector.current()]
        values = {k: v.get().strip() for k, v in fields.items()}
        origin = values.pop("origin")
        try:
            if not acquisition.valid_origin(settings, origin):
                raise ValueError()
            values["size"] = int(values["size"])
            values["max_seconds"] = int(values["max_seconds"])
            values["sha256"] = values["sha256"].lower()
            values["expires_at"] = values.pop("expiry") + "T00:00:00Z"
            values["review_clip"] = dict(version=1, min_seconds=int(values.pop("low")),
                                         max_seconds=int(values.pop("high")), topic_words=values.pop("topic").split())
            if captions.get():
                values["review_clip"].update(version=2, captions="PRESET")
            item = acquisition.Permission(**values, external_id=match.external_id, use="CLIP_ONLY")
            if item.expires_at <= utcnow():
                raise ValueError()
        except (ValueError, OverflowError):
            messagebox.showwarning("Discovery", "Проверьте сервер, размер до 2 ГиБ, SHA-256, права, дату ГГГГ-ММ-ДД, "
                                   "1–8 слов и границы клипа 1–180 с.", parent=window)
            return
        if not messagebox.askokcancel("Разрешение на нарезку",
                f"{match.slug} · {match.external_id} · {item.rights_class}\n{origin}\n{item.sha256}\n"
                f"Субтитры в первом мастере — {'включены' if captions.get() else 'выключены'}.\n"
                "Подтверждаю право на получение и нарезку этого файла до указанной даты. "
                "Сохранить разрешение и поставить задание до Review без публикации?", parent=window, default="cancel"):
            return
        engine = make_engine(settings.db_url)
        try:
            job = original_grant.register(engine, settings, match, origin, item)
        except (OSError, ValueError, RuntimeError):
            messagebox.showerror("Discovery", "Проверьте актуальность результата, сервер профиля и сохранённые "
                                 "разрешения. Существующее назначение изменить здесь нельзя.", parent=window)
            return
        finally:
            engine.dispose()
        state = "Задание добавлено" if job.created else "Задание уже сохранено"
        messagebox.showinfo("Discovery", f"{state} · {job.job_id}\n"
                            "Для обработки нужен сеанс Discovery. Обновите результаты поиска в Factory.", parent=window)
        window.destroy()

    ttk.Button(panel, text="Проверить и поставить в очередь…", command=submit).grid(
        row=15, columnspan=2, sticky="ew", pady=8)
    selector.focus_set()
    window.grab_set()
