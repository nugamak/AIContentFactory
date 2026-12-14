"""One-session opt-in for existing desktop worker pools. No model or credential setup."""


def choose(parent, cycle_sha):
    import tkinter as tk
    from tkinter import ttk

    dialog = tk.Toplevel(parent)
    dialog.title("Автопилот · один сеанс")
    dialog.transient(parent)
    box = ttk.Frame(dialog, padding=18)
    box.pack(fill="both", expand=True)
    ttk.Label(box, text="Пока студия открыта, продолжатся задания всех активных аккаунтов.").pack(anchor="w")
    ttk.Label(box, text="Монтаж и Review доступны всегда. Выберите дополнительные этапы.").pack(anchor="w")
    flags = {key: tk.BooleanVar(value=False) for key in ("discovery", "cycle_sha", "social_mock")}
    result = None

    def update():
        start.configure(state="normal" if any(flag.get() for flag in flags.values()) else "disabled")

    for key, text, hint in (
        ("discovery", "Поиск и нарезка разрешённых оригиналов",
         "Нужны локальная модель small и квота YouTube для нового поиска."),
        ("cycle_sha", "Локальная GPU · продолжить очередь, включая Daily",
         "Qwen, Wan и Piper по настройкам профиля." if cycle_sha else "В комплекте нет локального профиля GPU."),
        ("social_mock", "Социальные сети · имитация по расписанию",
         "Все запланированные тестовые отправки, включая просроченные. Без реальной публикации."),
    ):
        ttk.Checkbutton(box, text=text, variable=flags[key], command=update,
                        state="disabled" if key == "cycle_sha" and not cycle_sha else "normal").pack(
                            anchor="w", pady=(14, 1))
        ttk.Label(box, text=hint, wraplength=485).pack(anchor="w", padx=19)
    ttk.Label(box, text="Replicate и реальные публикации выключены. Выбор не сохраняется.").pack(
        anchor="w", pady=16)

    def confirm():
        nonlocal result
        result = {key: flag.get() for key, flag in flags.items()}
        result["cycle_sha"] = cycle_sha if result["cycle_sha"] else None
        dialog.destroy()

    start = ttk.Button(box, text="Запустить выбранные этапы", command=confirm, state="disabled")
    start.pack(fill="x")
    cancel = ttk.Button(box, text="Отмена", command=dialog.destroy)
    cancel.pack(fill="x", pady=(6, 0))
    dialog.bind("<Escape>", lambda _event: dialog.destroy())
    dialog.grab_set()
    cancel.focus_set()
    parent.wait_window(dialog)
    return result
