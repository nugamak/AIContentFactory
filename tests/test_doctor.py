from __future__ import annotations

from factory.backend.doctor import FAIL, OK, Doctor, render_text


def test_doctor_runs_every_group_without_crashing(migrated):
    checks = Doctor(migrated, quick=True).run_all()
    groups = {c.group for c in checks}
    assert {"system", "storage", "ffmpeg", "gpu", "database", "queue", "ports"} <= groups
    assert not any("check crashed" in c.detail for c in checks), render_text(checks)


def test_doctor_database_checks_pass_after_migration(migrated):
    checks = [c for c in Doctor(migrated, quick=True).run_all() if c.group == "database"]
    assert checks and all(c.status == OK for c in checks), checks


def test_doctor_reports_missing_ffmpeg(migrated, tmp_path):
    settings = migrated.model_copy(update={"ffmpeg_dir": tmp_path / "no-ffmpeg-here"})
    checks = [c for c in Doctor(settings, quick=True).run_all() if c.group == "ffmpeg"]
    assert checks[0].status == FAIL and "factory init --ffmpeg-from" in checks[0].detail
