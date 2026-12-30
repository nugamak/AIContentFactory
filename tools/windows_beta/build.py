"""Build the private x64 Windows kit from a trusted checkout and local caches only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[2]


def files(folder):
    for path in sorted(folder.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
            yield path


def frontend_notices(frontend):
    """Keep installed notices even when the UI was built in another checkout."""
    packages = json.loads((frontend / "package-lock.json").read_text(encoding="utf-8"))["packages"]
    notices = []
    for name, spec in packages.items():
        if not name.startswith("node_modules/"):
            continue
        folder = frontend / name
        licenses = sorted(p for p in folder.glob("LICENSE*") if p.is_file())
        if not (spec.get("dev") or spec.get("optional")):
            manifest = folder / "package.json"
            installed = json.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else {}
            if installed.get("version") != spec["version"]:
                raise SystemExit(f"Missing or mismatched {name}. Restore the locked frontend dependencies with npm ci.")
            # The compiler shim refers to the React root MIT license, shipped by react.
            shared = (
                name == "node_modules/react-compiler-runtime" and spec["version"] == "1.0.0"
                and spec.get("license") == packages.get("node_modules/react", {}).get("license") == "MIT"
                and (frontend / "node_modules/react/LICENSE").is_file()
            )
            if (not shared and not licenses) or any(not p.stat().st_size for p in licenses):
                raise SystemExit(f"Missing license for {name}. Restore the frontend dependencies and verify notices.")
        for path in licenses:
            notices.append((path, Path("notices") / name.removeprefix("node_modules/") / path.name))
    if not notices:
        raise SystemExit("No frontend notices found. Verify the frontend lockfile and installed packages.")
    return notices


def build(dest, ffmpeg, cycle_root=None, *, discovery=False):
    profile = None
    if cycle_root:
        sys.path.insert(0, str(ROOT))
        from factory.local_cycle import MANIFEST, build_profile
        profile = build_profile(cycle_root)
    if sys.platform != "win32" or sys.version_info[:2] != (3, 11) or sys.maxsize < 2**32:
        raise SystemExit("Use the standalone 64-bit Windows CPython 3.11 build with Tk")
    runtime = Path(sys.base_prefix).resolve(strict=True)
    ui = ROOT / "frontend/dist"
    if not (ui / "index.html").is_file():
        raise SystemExit("Build the production frontend first")
    notices = frontend_notices(ui.parent)
    dest.mkdir(parents=True, exist_ok=False)
    archive = dest / "Factory.zip"
    source = subprocess.check_output(["git", "ls-files", "-z", "--", "factory", "configs", "pyproject.toml"],
                                     cwd=ROOT).decode().split("\0")
    with tempfile.TemporaryDirectory(prefix="factory-stage-") as work:
        env = dict(os.environ, UV_PROJECT_ENVIRONMENT=str(Path(work) / "deps"))
        subprocess.run(["uv", "sync", "--locked", "--offline", "--no-install-project", "--no-dev",
                        "--extra", "editing", *(["--extra", "asr"] if discovery else []),
                        "--link-mode", "copy"], cwd=ROOT, env=env, check=True)
        deps = Path(work) / "deps/Lib/site-packages"
        seen = set()
        with ZipFile(archive, "x", ZIP_DEFLATED, compresslevel=2) as z:
            def add(path, name):
                key = Path(name).as_posix()
                if path.resolve() != path.absolute() or key.lower() in seen:
                    raise ValueError(f"Linked or duplicate input: {key}")
                seen.add(key.lower())
                z.write(path, key)

            for name in filter(None, source):
                add(ROOT / name, name)
            for path in files(ui):
                if path.suffix not in {".js", ".css", ".woff2", ".html", ".svg", ".png", ".ico", ".webp", ".txt"}:
                    raise ValueError(f"Unexpected frontend asset: {path.name}")
                add(path, path.relative_to(ROOT))
            for name in ("python.exe", "pythonw.exe", "python3.dll", "python311.dll", "vcruntime140.dll",
                         "vcruntime140_1.dll", "LICENSE.txt"):
                add(runtime / name, "runtime/" + name)
            for directory in ("Lib", "DLLs", "tcl"):
                for path in files(runtime / directory):
                    if "site-packages" not in path.parts and "test" not in path.parts:
                        add(path, Path("runtime") / path.relative_to(runtime))
            for path in files(deps):
                if path.name not in {"_virtualenv.pth", "_virtualenv.py", "uv_cache.json"}:
                    add(path, Path("runtime/Lib/site-packages") / path.relative_to(deps))
            for name in ("bin/ffmpeg.exe", "bin/ffprobe.exe", "LICENSE", "README.txt"):
                add(ffmpeg / name, "tools/ffmpeg/" + name)
            for path, name in notices:
                add(path, name)
            z.writestr("runtime/python311._pth", ".\nDLLs\nLib\n..\nimport site\n")
            if profile:
                z.writestr(MANIFEST, profile)
            z.writestr("portable-v1", "AI Content Factory Windows Beta\n")
        with archive.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        code = Path(__file__).with_name("Setup.cs").read_text(encoding="utf-8")
        src = Path(work) / "Setup.cs"
        src.write_text(code.replace("@PAYLOAD@", digest).replace("@DISCOVERY@", str(discovery).lower()).replace(
            "@CYCLE@", hashlib.sha256(profile).hexdigest() if profile else ""), encoding="utf-8-sig")
        compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        subprocess.run([compiler, "/nologo", "/target:winexe", "/platform:x64", "/r:System.IO.Compression.dll",
                        "/r:Microsoft.CSharp.dll", "/r:System.Drawing.dll", "/win32icon:" + str(ui / "favicon.ico"),
                        "/out:" + str(dest / "Factory.exe"), src], check=True)
        print(f"Payload SHA-256 {digest}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    parser.add_argument("ffmpeg_build", type=Path)
    parser.add_argument("--cycle-root", type=Path, help="Trusted local provider installation under this user's home")
    parser.add_argument("--with-discovery", action="store_true", help="Include the offline CPU ASR runtime, without weights")
    args = parser.parse_args()
    build(args.destination.resolve(), args.ffmpeg_build.resolve(), args.cycle_root, discovery=args.with_discovery)
