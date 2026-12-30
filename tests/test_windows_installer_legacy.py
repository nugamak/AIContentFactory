"""Exercise the actual installer across a legacy partial tree, without running a desktop session."""

import hashlib
import os
from pathlib import Path
import subprocess
from zipfile import ZipFile, ZipInfo

import pytest


pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows desktop installer")

# Invoke Manage, including its archive checks, extraction, probes and local shortcut.
# The alternative entry point avoids displaying a window or starting the application.
_DRIVER = r"""
using System;
using System.IO;
using System.Reflection;
using System.Threading.Tasks;

class Recovery {
    [STAThread]
    static int Main(string[] args) {
        try {
            Task.Run(() => typeof(Setup).GetMethod("Manage", BindingFlags.Static | BindingFlags.NonPublic)
                .Invoke(null, new object[] { args[0] })).GetAwaiter().GetResult();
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
            if (reason is IOException && reason.Message == "Unrecognized shortcut") return 43;
            if (reason is IOException && (reason.HResult & 0xFFFF) == 32) return 44;
            Console.Error.WriteLine(reason);
            return 1;
        }
        return 0;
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
    members["portable-v1"] = b"AI Content Factory Windows Beta\n"
    with ZipFile(payload, "w") as archive:
        for name, content in members.items():
            archive.writestr(ZipInfo(name), content)
    digest = hashlib.sha256(payload.read_bytes()).hexdigest()
    code = (Path(__file__).resolve().parents[1] / "tools/windows_beta/Setup.cs").read_text(encoding="utf-8")
    code = code.replace("@PAYLOAD@", digest).replace("@CYCLE@", "").replace("@DISCOVERY@", "false")
    # Keep the real socket guard, but never contend with a user's running desktop instance.
    assert code.count("IPAddress.Loopback, 4771") == 1
    driver = _compile(folder, "Recovery", code.replace("IPAddress.Loopback, 4771", "IPAddress.Loopback, 0"), _DRIVER)
    app = folder / "Factory Beta" / ("app-" + digest[:12])

    def install(action="install"):
        return subprocess.run([driver, action], cwd=folder, timeout=35).returncode

    return app, members, install


def _read_link(path):
    import pythoncom
    from win32com.shell import shell

    link = pythoncom.CoCreateInstance(
        shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink
    )
    link.QueryInterface(pythoncom.IID_IPersistFile).Load(str(path))
    return link


def _check_link(path, app):
    link = _read_link(path)
    assert link.GetPath(4)[0] == str(app / "runtime/pythonw.exe")
    assert link.GetWorkingDirectory() == str(app)
    assert link.GetArguments() == "-E -s -B -m factory.desktop"
    assert link.GetIconLocation() == (str(app / "frontend/dist/favicon.ico"), 0)
    assert link.GetDescription() == "AI Content Factory - Portable Beta"


def test_legacy_partial_survives_same_folder_recovery_and_next_release(tmp_path):
    folder = tmp_path / "Копия 410 東京"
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
        _check_link(link, app)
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
    assert newer != app
    with link.open("rb"):
        assert upgrade() == 44
    assert link.read_bytes() == previous_link and list(home.glob("*.lnk")) == [link]
    check_protected()
    assert upgrade() == 0
    _check_link(link, newer)
    assert all((newer / name).read_bytes() == content for name, content in members.items())
    assert probes.read_bytes() == b"PPP" * 4
    check_protected()

    # Removing the previous release must not remove the newer shortcut.
    old_again, _, old = _kit(folder, probe, b"old")
    current_link = link.read_bytes()
    assert old_again == app and old("remove") == 0
    assert link.read_bytes() == current_link
    check_protected()

    # A foreign target is protected even if it copied the marker and arguments.
    import pythoncom
    app_again, _, reinstall = _kit(folder, probe, b"new")
    assert app_again == newer
    foreign = _read_link(link)
    foreign.SetPath(str(folder / "Stub.exe"))
    foreign.QueryInterface(pythoncom.IID_IPersistFile).Save(str(link), 1)
    before_foreign = link.read_bytes()
    assert reinstall() == 43
    assert link.read_bytes() == before_foreign
    check_protected()

    foreign.SetPath(str(newer / "runtime/pythonw.exe"))
    foreign.SetArguments("-m another.module")
    foreign.QueryInterface(pythoncom.IID_IPersistFile).Save(str(link), 1)
    before_foreign = link.read_bytes()
    assert reinstall() == 43 and reinstall("remove") == 43
    assert link.read_bytes() == before_foreign
    assert all((newer / name).read_bytes() == content for name, content in members.items())
    check_protected()
