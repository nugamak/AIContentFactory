"""CI82 regressions: real mkdir/resolve scheduling and native bare ShimGen protocol.

The Windows fixture uses the existing OS C# compiler, never a package install.
POSIX uses the existing Python interpreter for the same relative-target protocol.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from master_helpers import media, s2
from test_pipeline_ingest import app_settings, client, engine
from test_pipeline_ingest import (
    test_concurrent_finalize_of_one_upload_creates_one_source_and_one_run as _finalize_contract,
)
from test_pipeline_prepare import env as prepare_env
from test_s22a_safety_gates import change_preserving_stat
from test_s22a_safety_gates import (
    test_worker_rejects_stat_preserving_real_executable_change as _executable_contract,
)

from factory.backend.core import ffmpeg as ff


@pytest.mark.parametrize("same_key", [True, False])
def test_finalize_survives_source_directory_creation_during_resolve(
    client, app_settings, engine, monkeypatch, same_key,
):
    """Schedule real directory creation; never fabricate a path or an OS error.

    On Windows, missing-parent (3) can become missing-file (2) during realpath.
    POSIX exercises the corresponding real directory-creation/concurrency contract.
    """
    real_resolve = os.path.realpath
    released, lock = threading.Event(), threading.Lock()
    state = {"owner": None, "created": False, "resolved": []}

    def destination(raw):
        path = Path(os.fsdecode(raw))
        return path.parent.name == "src" and path.suffix == ".mp4"

    def owner(raw):
        if not destination(raw):
            return False
        with lock:
            if state["owner"] is None:
                state["owner"] = threading.get_ident()
            mine = state["owner"] == threading.get_ident()
        if not mine:
            assert released.wait(10), "directory-race scheduling did not complete"
        return mine

    def create_parent(raw):
        failures = []

        def create():
            try:
                Path(raw).parent.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                failures.append(exc)

        actor = threading.Thread(target=create)
        actor.start()
        actor.join(5)
        assert not actor.is_alive() and not failures
        state["created"] = True

    if os.name == "nt":
        import ntpath

        real_get = ntpath._getfinalpathname

        def get_final(raw):
            mine = owner(raw)
            try:
                return real_get(raw)
            except OSError as exc:
                if mine and exc.winerror == 3 and not state["created"]:
                    create_parent(raw)
                raise

        monkeypatch.setattr(ntpath, "_getfinalpathname", get_final)

    def resolve(raw, *args, **kwargs):
        try:
            if os.name != "nt" and owner(raw) and not Path(raw).parent.exists():
                create_parent(raw)
            result = real_resolve(raw, *args, **kwargs)
            if destination(raw):
                state["resolved"].append(Path(result))
            return result
        finally:
            if destination(raw) and state["owner"] == threading.get_ident():
                released.set()

    monkeypatch.setattr(os.path, "realpath", resolve)
    _finalize_contract(client, app_settings, engine, same_key)
    assert state["resolved"]
    assert all(path.is_relative_to(app_settings.media_dir.resolve()) for path in state["resolved"])


_CSHARP_SHIM = r'''
using System;
using System.IO;
using System.Diagnostics;
class TestShim {
    static int Main(string[] args) {
        string target = Path.GetFullPath(Path.Combine(
            Path.GetDirectoryName(typeof(TestShim).Assembly.Location), @"..\package\TOOL.exe"));
        foreach (string arg in args) if (arg.Contains("shimgen-noop")) {
            Console.WriteLine("[shim]: Set up Shim to run with the following parameters:");
            Console.WriteLine("  path to executable: " + target);
            return -1;
        }
        if (!File.Exists(target)) return 1;
        // Fixed version flags and generated paths only; no shell.
        string joined = String.Join(" ", Array.ConvertAll(args, a => "\"" + a.Replace("\"", "\\\"") + "\""));
        var info = new ProcessStartInfo(target, joined);
        info.UseShellExecute = false;
        info.CreateNoWindow = true;
        info.RedirectStandardOutput = true;
        info.RedirectStandardError = true;
        using (var child = Process.Start(info)) {
            string stdout = child.StandardOutput.ReadToEnd();
            string stderr = child.StandardError.ReadToEnd();
            child.WaitForExit();
            Console.Out.Write(stdout);
            Console.Error.Write(stderr);
            return child.ExitCode;
        }
    }
}
'''


def _native_bare_shim(tool, tools, directory):
    target = ff.encoding_binary(getattr(tools, tool), tool)
    assert target is not None
    package, bin_dir = directory / "package", directory / "bin"
    package.mkdir()
    bin_dir.mkdir()
    shutil.copy2(target, package / (tool + ff.EXE))
    shim = bin_dir / (tool + ff.EXE)
    if os.name == "nt":
        compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        assert compiler.is_file(), "the native Windows protocol fixture requires the existing OS C# compiler"
        source = directory / "shim.cs"
        source.write_text(_CSHARP_SHIM.replace("TOOL", tool), encoding="utf-8")
        built = subprocess.run(
            [str(compiler), "/nologo", "/target:exe", "/out:" + str(shim), str(source)],
            capture_output=True, text=True, timeout=45,
        )
        assert built.returncode == 0, built.stdout + built.stderr
    else:
        script = "#!" + sys.executable + "\n" + r'''
import subprocess, sys
from pathlib import Path
p = Path(__file__).absolute().parent / ".." / "package" / "TOOL"
if any("shimgen-noop" in arg for arg in sys.argv[1:]):
    print("[shim]: parameters\n  path to executable: " + str(p))
    raise SystemExit(255)
if not p.is_file():
    print("test shim target missing", file=sys.stderr)
    raise SystemExit(1)
raise SystemExit(subprocess.call([str(p), *sys.argv[1:]]))
'''
        shim.write_text(script.replace("TOOL", tool), encoding="utf-8")
        shim.chmod(shim.stat().st_mode | 0o111)
    image = shim.read_bytes()
    assert b"--shimgen-" not in image and "--shimgen-".encode("utf-16-le") not in image
    assert b"shimgen-noop" in image or "shimgen-noop".encode("utf-16-le") in image
    version = ff.run(shim, ["-hide_banner", "-version"], timeout=20)
    assert version.ok and version.stdout.startswith(tool + " version "), version.stderr
    return shim


@pytest.mark.parametrize("tool", ["ffmpeg", "ffprobe"])
def test_worker_rejects_changed_real_target_behind_bare_native_shim(
    s2, tmp_path, tmp_path_factory, monkeypatch, tool,
):
    # Short session-owned fixture paths also work with the existing Windows framework compiler.
    shim = _native_bare_shim(tool, s2.tools, tmp_path_factory.mktemp("bare-shim"))
    tools = ff.FFmpegTools(
        shim if tool == "ffmpeg" else s2.tools.ffmpeg,
        shim if tool == "ffprobe" else s2.tools.ffprobe,
    )
    monkeypatch.setattr(s2, "tools", tools)
    _executable_contract(s2, tmp_path, monkeypatch, tool)


@pytest.mark.parametrize("tool", ["ffmpeg", "ffprobe"])
@pytest.mark.parametrize("encoding", ["ascii", "utf-16-le"])
def test_bare_shim_marker_fingerprints_target_bytes(tmp_path, monkeypatch, tool, encoding):
    target = tmp_path / "target" / (tool + ff.EXE)
    target.parent.mkdir()
    target.write_bytes(b"MZ real build A")
    shim = tmp_path / "shim" / (tool + ff.EXE)
    shim.parent.mkdir()
    shim.write_bytes(b"MZ " + "shimgen-help shimgen-noop".encode(encoding))

    def run(exe, args, **kwargs):
        if args == ["--shimgen-noop"]:
            return ff.RunResult(-1, "[shim]: parameters\n  path to executable: " + str(target) + "\n", "")
        return ff.RunResult(0, tool + " version regression\n", "")

    monkeypatch.setattr(ff, "run", run)
    assert ff.encoding_binary(shim, tool) == target.resolve()
    tools = ff.FFmpegTools(shim if tool == "ffmpeg" else target, shim if tool == "ffprobe" else None)
    before = ff.fingerprint(tools, tool, fresh=True)
    assert before is not None
    change_preserving_stat(target)
    after = ff.fingerprint(tools, tool, fresh=True)
    assert after is not None and after != before