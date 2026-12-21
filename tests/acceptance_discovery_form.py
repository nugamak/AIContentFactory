"""Windows source-form smoke. No visible window, saved permission or operation on real data."""
import pytest

from factory import desktop_originals as desktop
from factory.backend.discovery import original_grant
from tests.test_discovery import disc, make_profile, run_now


def test_caption_switch_is_explicit_in_grant_confirmation(disc, monkeypatch):
    tk = pytest.importorskip("tkinter")
    from tkinter import messagebox, ttk

    settings, engine, user, _ = disc
    profile = make_profile(settings, engine, user)
    run_now(settings, engine, user, profile["id"])
    parent = tk.Tk()
    parent.withdraw()
    try:
        shown, errors, attempted = [], [], []

        def confirm(title, text, **kw):
            shown.append((text, kw["default"]))
            return False

        def warn(*args, **kw):
            errors.append(args)

        monkeypatch.setattr(messagebox, "askokcancel", confirm)
        for key in ("showwarning", "showerror", "showinfo"):
            monkeypatch.setattr(messagebox, key, warn)
        monkeypatch.setattr(original_grant, "register", lambda *a: attempted.append(a))
        desktop.show_originals(parent, settings)
        dialog, = parent.winfo_children()
        dialog.withdraw()
        pane, = dialog.winfo_children()
        widgets = pane.winfo_children()
        choice, rights = [w for w in widgets if isinstance(w, ttk.Combobox)]
        choice.current(0)
        rights.current(0)
        fields = [w for w in widgets if type(w) is ttk.Entry]
        values = ["http://127.0.0.1:8081", "3"*64, "300", None, "Own test recording",
                  "Synthetic test data", None, "game", None, None]
        for field, value in zip(fields, values, strict=True):
            if value is not None:
                field.insert(0, value)
        submit, = [w for w in widgets if type(w) is ttk.Button]
        captions, = [w for w in widgets if type(w) is ttk.Checkbutton]
        assert not captions.instate(["selected"])
        submit.invoke()
        captions.invoke()
        assert captions.instate(["selected"])
        submit.invoke()
        assert not errors and not attempted
        assert [action for _, action in shown] == ["cancel", "cancel"]
        assert "выключены" in shown[0][0] and "включены" in shown[1][0]
    finally:
        parent.destroy()
