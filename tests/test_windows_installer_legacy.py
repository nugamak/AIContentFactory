"""Exercise the actual installer across a legacy partial tree, without running a desktop session."""

import hashlib
import os
from pathlib import Path
import subprocess
from zipfile import ZipFile

import pytest


pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows desktop installer")

# Invoke Manage, including its archive checks, extraction, probes and local shortcut.
# The alternative entry point avoids displaying a window or starting the application.
_DRIVER = r"""
using System;
using System.IO;
using System.Reflection;

class Recovery {
    [STAThread]
    static int Main(string[] args) {
        try {
            typeof(Setup).GetMethod("Manage", BindingFlags.Static | BindingFlags.NonPublic)
                .Invoke(null, new object[] { "install" });
        } catch (TargetInvocationException ex) {
            var reason = ex.InnerException;
            // Older kits had only InvalidDataException. New installers must identify
            // a conflicting installed file, separately from a missing or bad ZIP.
            if (reason is InvalidDataException &&
                typeof(Setup).GetNestedType("KitProblem", BindingFlags.NonPublic) == null)
                return 42;
            if (reason.GetType().Name == "KitProblem" &&
                reason.Message.StartsWith("Файл программы повреждён или изменён", StringComparison.Ordinal))
                return 42;
            throw;
        }
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        dynamic link = shell.CreateShortcut(Path.GetFullPath(@"Factory Beta\Factory.lnk"));
        string app = Path.GetFullPath(Path.Combine("Factory Beta", args[0]));
        return link.WorkingDirectory == app &&
               link.TargetPath == Path.Combine(app, @"runtime\pythonw.exe") ? 0 : 43;
    }
}
"""

# The installer invokes three executables. Use harmless, local, deterministic probes.
_PROBE = r"""
using System.IO;
class Stub {
    static void Main() {
        File.AppendAllText(Path.GetFullPath(@"..\probes.txt"), "P");
    }
}
"""


def _compile(folder, name, *sources):
    compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    exe = folder / (name + ".exe")
    files = []
    for i, body in enumerate(sources):
        path = folder / f"{name}-{i}.cs"
        path.write_text(body, encoding="utf-8-sig")
        files.append(path)
    subprocess.run(
        [compiler, "/nologo", "/platform:x64", "/main:" + name, "/r:System.IO.Compression.dll",
         "/r:Microsoft.CSharp.dll", "/r:System.Drawing.dll", "/out:" + str(exe), *files],
        check=True, timeout=45,
    )
    return exe


def _kit(folder, probe, version):
    payload = folder / "Factory.zip"
    members = {n: probe for n in ("runtime/python.exe", "runtime/pythonw.exe",
                                  "tools/ffmpeg/bin/ffprobe.exe", "tools/ffmpeg/bin/ffmpeg.exe")}
    members["version.txt"] = version
    with ZipFile(payload, "w") as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    digest = hashlib.sha256(payload.read_bytes()).hexdigest()
    code = (Path(__file__).resolve().parents[1] / "tools/windows_beta/Setup.cs").read_text(encoding="utf-8")
    code = code.replace("@PAYLOAD@", digest).replace("@CYCLE@", "").replace("@DISCOVERY@", "false")
    # Keep the real socket guard, but never contend with a user's running desktop instance.
    assert code.count("IPAddress.Loopback, 4771") == 1
    driver = _compile(folder, "Recovery", code.replace("IPAddress.Loopback, 4771", "IPAddress.Loopback, 0"), _DRIVER)
    app = folder / "Factory Beta" / ("app-" + digest[:12])

    def install():
        return subprocess.run([driver, app.name], cwd=folder, timeout=35).returncode

    return app, members, install


def test_legacy_partial_survives_same_folder_recovery_and_next_release(tmp_path):
    folder = tmp_path / "Копия 410"
    folder.mkdir()
    home = folder / "Factory Beta"
    data = home / "data/desktop-local"
    project = data / "db/factory.sqlite3"
    master = data / "media/account/runs/version/master.mp4"
    stale = home / ".unpack-interrupted.tmp"
    protected = {project: b"project revisions", master: b"saved master bytes", stale: b"stale"}
    for path, content in protected.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    probe = _compile(folder, "Stub", _PROBE).read_bytes()
    app, files, install = _kit(folder, probe, b"old")
    broken = app / "tools/ffmpeg/bin/ffmpeg.exe"
    broken.parent.mkdir(parents=True)
    broken.write_bytes(probe[:127])
    probes = home / "probes.txt"
    link = home / "Factory.lnk"

    def check_protected():
        for path, expected in protected.items():
            assert path.read_bytes() == expected

    # A legacy truncated final file cannot safely be assumed to belong to setup.
    assert install() == 42
    assert broken.read_bytes() == probe[:127]
    assert not probes.exists() and not link.exists()
    check_protected()

    # Simulate the operator preserving the entire incomplete program folder, never data.
    preserved = home / "saved-interrupted-app"
    before = {p.relative_to(app): p.read_bytes() for p in app.rglob("*") if p.is_file()}
    app.rename(preserved)
    protected.update({preserved / name: content for name, content in before.items()})
    for attempts in (1, 2):
        assert install() == 0
        assert all((app / name).read_bytes() == content for name, content in files.items())
        assert probes.read_bytes() == b"PPP" * attempts
        check_protected()

    # Same size but different contents must not be repaired in place either.
    modified = b"X" + probe[1:]
    broken.write_bytes(modified)
    previous_link = link.read_bytes()
    assert install() == 42
    assert link.read_bytes() == previous_link and probes.read_bytes() == b"PPP" * 2
    protected[broken] = modified
    check_protected()

    # A different verified release can coexist with both remnants in the same home.
    newer, members, upgrade = _kit(folder, probe, b"new")
    assert newer != app and upgrade() == 0
    assert all((newer / name).read_bytes() == content for name, content in members.items())
    assert probes.read_bytes() == b"PPP" * 3
    check_protected()
