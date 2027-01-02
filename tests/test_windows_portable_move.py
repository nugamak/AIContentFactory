"""Move a closed Windows kit and its actual SQLite / media profile to a fresh root."""

from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

import pytest

from factory.backend.api.app import create_app
from factory.backend.database.migrate import upgrade
from factory.backend.services.config_service import seed_from_files
from factory.desktop import local_settings
from tests.loopback_client import TestClient
from test_creative_library import plan
from test_pipeline_prepare import tools_or_skip
from test_social_daily import creative, ok
from test_studio_muse_source import ROOT, UI, execute, finish, source_bytes, submit
from test_windows_installer_legacy import _check_link, _compile, _kit, _read_link

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows shortcut and portable profile")

# Only the shell target records its launch. The API and FFmpeg run in the test environment.
_PROBE = r"""
using System;
using System.IO;
using System.Reflection;
class Stub {
    static void Main(string[] args) {
        string exe = Assembly.GetExecutingAssembly().Location;
        if (Path.GetFileName(exe) == "pythonw.exe")
            File.WriteAllLines(@"..\opened.txt", new[] {exe, Environment.CurrentDirectory, String.Join(" ",args)});
    }
}
"""


def _volume(path):
    import win32file

    return win32file.GetVolumeNameForVolumeMountPoint(win32file.GetVolumePathName(str(path.resolve())))


def _destination(tmp_path):
    # Only use a second writable scratch area on ephemeral hosted Windows runners.
    # A second letter on the same volume must never count as a cross-volume result.
    if os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted":
        for candidate in (Path(os.environ["RUNNER_TEMP"]), Path.home() / "AppData/Local/Temp"):
            if candidate.is_dir() and _volume(candidate) != _volume(tmp_path):
                return candidate
    return tmp_path


def _disk_layout():
    # Optional hosted-runner evidence. Volume IDs cannot establish physical disk identity.
    if os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        return "not queried"
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
             "Get-Partition -DriveLetter C,D -ErrorAction Stop | "
             "Select-Object DriveLetter,DiskNumber,PartitionNumber | ConvertTo-Json -Compress"],
            capture_output=True, text=True, timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def _launch(home, app):
    import win32api
    import win32event
    import win32process
    from win32com.shell import shell, shellcon

    link = home / "Factory.lnk"
    _check_link(link, app)
    process = shell.ShellExecuteEx(fMask=shellcon.SEE_MASK_NOCLOSEPROCESS, lpFile=str(link), nShow=0)["hProcess"]
    try:
        assert win32event.WaitForSingleObject(process, 15000) == 0
        assert win32process.GetExitCodeProcess(process) == 0
    finally:
        win32api.CloseHandle(process)
    assert (home / "opened.txt").read_text(encoding="utf-8-sig").splitlines() == [
        str(app / "runtime/pythonw.exe"), str(app), "-E -s -B -m factory.desktop",
    ]


def _profile(home, settings):
    root = Path(_read_link(home / "Factory.lnk").GetWorkingDirectory())
    local = local_settings(root)
    assert local.data_dir == home / "data/desktop-local"
    return local.model_copy(update={"configs_dir": settings.configs_dir, "ffmpeg_dir": tools_or_skip(settings).bin_dir})


def _files(folder):
    return {f.relative_to(folder): sha256(f.read_bytes()).digest() for f in folder.rglob("*") if f.is_file()}


def test_closed_portable_move(tmp_path, settings, capsys):
    source = tmp_path / "Before"
    source.mkdir()
    stub = _compile(source, "Stub", _PROBE).read_bytes()
    app, _, install = _kit(source, stub, b"portable")
    assert install() == 0
    config = _profile(app.parent, settings)
    config.ensure_dirs()
    upgrade(config.db_url, config.db_path, config.backups_dir)
    documents = {}
    with TestClient(create_app(config)) as api:
        with api.app.state.session_factory.begin() as session:
            seed_from_files(session, config.configs_dir)
        for slug in ("gaming", "food"):
            library = f"/api/accounts/{slug}/creative-library"
            actor, project = creative(api, slug)
            ok(api.put(f"{library}/plans/{project}?expected=1", headers=UI, json=plan(actor)))
            for version in (1, 2):
                path = f"{library}/documents/plan/{project}?version={version}"
                documents[path] = ok(api.get(path))
        ok(api.post(ROOT + "/connect", headers=UI))
        url, _, job = submit(api, "Portable recovery")
        db = api.app.state.engine
        execute(config, db, job)
        before = finish(api, db, config, url, job)
        original = source_bytes(db, config, job)

    with TemporaryDirectory(prefix="kd-", dir=_destination(tmp_path)) as scratch:
        dest = Path(scratch) / "Перенос 東京"
        home = dest / "Factory Beta"
        snapshot = _files(source)
        shutil.copytree(source, dest)
        assert _files(dest) == snapshot
        different = _volume(source) != _volume(dest)
        source.rename(tmp_path / "Closed backup")
        assert not source.exists()
        subprocess.run([dest / "Recovery.exe", "install"], cwd=dest, check=True, timeout=40)
        _launch(home, home / app.name)
        moved = _profile(home, settings)
        assert moved.db_path.is_file()
        with TestClient(create_app(moved)) as api:
            for path, expected in documents.items():
                assert ok(api.get(path)) == expected
            assert ok(api.get(url)) == before
            assert source_bytes(api.app.state.engine, moved, job) == original
            review, master = before["review"], before["master"]
            item = ok(api.get(f"/api/accounts/gaming/pipeline-runs/{review['run_id']}/review"))["items"][0]
            assert item["id"] == review["item_id"] and item["current_edit_version_id"] == review["edit_version_id"]
            assert item["approval_render"]["artifact_id"] == master["id"]
            download = f"/api/accounts/gaming/content-items/{item['id']}/approval-renders/{master['id']}"
            response = api.get(download)
            assert response.status_code == 200 and response.headers["content-type"] == "video/mp4"
            assert sha256(response.content).hexdigest() == master["sha256"]
            assert api.get(download.replace("gaming", "food")).status_code == 404
            assert ok(api.get(url))["counts"] == {"create": 1, "status": 1, "content": 1}
        assert not source.exists() and _files(tmp_path / "Closed backup") == snapshot
        layout = _disk_layout()
        with capsys.disabled():
            print(f"\nPortable move {tmp_path.drive} -> {dest.drive} distinct_volumes={different} "
                  f"projects=2 revisions=4 mock=1/1/1 master_sha256={master['sha256']} "
                  f"windows_partitions={layout}")
