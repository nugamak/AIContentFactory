"""S1.2c: the pinned dependency set and the Windows cuBLAS runtime loader (DECISIONS S1.2c-PINS, S1.2c-CUBLAS)."""

from __future__ import annotations

import base64
import hashlib
import itertools
import json
import os
import re
import subprocess
import sys
import textwrap
import tomllib
from importlib import metadata
from pathlib import Path

import pytest

from asr_helpers import ROOT
from factory.backend.asr import gpu_runtime as rt
from factory.backend.workers import gpu_probe

# -- the dependency pins (pyproject.toml extras, uv.lock) ------------------------------------------------------

ASR_PINS = {"faster-whisper": "1.2.1", "ctranslate2": "4.8.3", "onnxruntime": "1.31.0", "av": "18.1.0",
            "tokenizers": "0.23.3", "huggingface-hub": "2.2.0"}


def _pyproject() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def _locked() -> dict[str, str]:
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    return {p["name"]: p["version"] for p in lock["package"]}


def test_the_asr_extras_pin_exactly_the_approved_versions():
    project = _pyproject()["project"]
    extras = project["optional-dependencies"]
    assert sorted(extras["asr"]) == sorted(f"{name}=={version}" for name, version in ASR_PINS.items())
    assert extras["asr-gpu"] == [f"{rt.CUBLAS_DIST}=={rt.CUBLAS_DIST_VERSION}; sys_platform == 'win32'"]
    assert ASR_PINS[rt.CTRANSLATE2_DIST] == rt.CTRANSLATE2_VERSION
    base = {re.match(r"[A-Za-z0-9_.-]+", dep).group(0) for dep in project["dependencies"]}
    assert not base & {*ASR_PINS, rt.CUBLAS_DIST}                  # optional only: a plain `uv sync` installs none


def test_the_lock_resolves_the_pins_and_nothing_the_decisions_exclude():
    locked = _locked()
    for name, version in {**ASR_PINS, rt.CUBLAS_DIST: rt.CUBLAS_DIST_VERSION}.items():
        assert locked[name] == version, name
    for excluded in ("nvidia-cudnn-cu12", "torch", "onnxruntime-gpu", "nvidia-cuda-runtime-cu12"):
        assert excluded not in locked, excluded
    assert "exclude-dependencies" not in json.dumps(_pyproject().get("tool", {}).get("uv", {}))   # S1.2c: not yet


# -- a fake, but real-format, installed wheel ------------------------------------------------------------------


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()


def wheel(tmp_path: Path, *, version: str = rt.CUBLAS_DIST_VERSION, record: bool = True,
          sizes: dict[str, int] | None = None, listed: tuple[str, ...] = rt.LOAD_ORDER):
    """A site-packages dir with nvidia/cublas/bin/*.dll and a dist-info (METADATA + RECORD) like the real wheel."""
    site = tmp_path / "site-packages"
    bin_dir = site / "nvidia" / "cublas" / "bin"
    bin_dir.mkdir(parents=True)
    rows = []
    for name in rt.LOAD_ORDER:
        data = name.encode() * 50
        (bin_dir / name).write_bytes(data)
        if name in listed:
            rows.append(f"nvidia/cublas/bin/{name},sha256={_b64(data)},{(sizes or {}).get(name, len(data))}")
    info = site / f"nvidia_cublas_cu12-{version}.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {rt.CUBLAS_DIST}\nVersion: {version}\n",
                                   encoding="utf-8")
    if record:
        (info / "RECORD").write_text("\n".join([*rows, f"{info.name}/METADATA,,", f"{info.name}/RECORD,,"]) + "\n",
                                     encoding="utf-8")
    dist = metadata.PathDistribution(info)

    def distribution(name: str):
        if name != rt.CUBLAS_DIST:
            raise metadata.PackageNotFoundError(name)
        return dist

    return site, bin_dir, distribution


def test_the_pinned_dlls_are_found_through_the_package_metadata_in_load_order(tmp_path):
    site, bin_dir, dist = wheel(tmp_path)
    paths = rt.locate_cublas(distribution=dist, roots=[site])
    assert [p.name for p in paths] == ["cublasLt64_12.dll", "cublas64_12.dll"]
    assert all(p.is_absolute() and p.is_relative_to(bin_dir.resolve()) for p in paths)


def test_the_default_roots_are_this_environment_site_packages():
    roots = rt.environment_roots()
    assert roots and all(Path(r).is_relative_to(Path(sys.prefix)) for r in roots)


def test_a_package_that_is_not_installed_is_cublas_missing_and_definitive(tmp_path):
    def nothing(name):
        raise metadata.PackageNotFoundError(name)

    with pytest.raises(rt.CublasMissing) as err:
        rt.locate_cublas(distribution=nothing, roots=[tmp_path])
    assert err.value.code == "CUBLAS_MISSING" and gpu_probe.classify(False, err.value.code) == "DEFINITIVE_UNAVAILABLE"


@pytest.mark.parametrize("name", rt.LOAD_ORDER)
def test_a_pinned_dll_that_is_gone_from_disk_is_cublas_missing(tmp_path, name):
    site, bin_dir, dist = wheel(tmp_path)
    (bin_dir / name).unlink()
    with pytest.raises(rt.CublasMissing, match=name):
        rt.locate_cublas(distribution=dist, roots=[site])


@pytest.mark.parametrize("damage", ["version", "no_record", "not_listed", "size"])
def test_a_runtime_that_is_present_but_not_the_pinned_one_is_untrusted_never_missing(tmp_path, damage):
    kwargs = {"version": {"version": "12.9.1.4"}, "no_record": {"record": False},
              "not_listed": {"listed": ("cublas64_12.dll",)}, "size": {"sizes": {"cublas64_12.dll": 1}}}[damage]
    site, _bin, dist = wheel(tmp_path, **kwargs)
    with pytest.raises(rt.CublasUntrusted) as err:
        rt.locate_cublas(distribution=dist, roots=[site])
    assert err.value.code == "CUBLAS_UNTRUSTED" and gpu_probe.classify(False, err.value.code) == "UNKNOWN"


def test_a_runtime_outside_this_environment_is_untrusted(tmp_path):
    _site, _bin, dist = wheel(tmp_path)
    with pytest.raises(rt.CublasUntrusted, match="outside"):
        rt.locate_cublas(distribution=dist, roots=[tmp_path / "some-other-venv" / "Lib" / "site-packages"])


def _dir_link(link: Path, target: Path) -> None:
    """A directory symlink, or a Windows junction (no privilege needed); skip only when neither can be made."""
    try:
        os.symlink(target, link, target_is_directory=True)
        return
    except (OSError, NotImplementedError):
        pass
    if sys.platform == "win32":
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, check=False)
        if done.returncode == 0 and link.exists():
            return
    pytest.skip("this environment cannot create a symlink or junction")


def test_a_dll_directory_link_that_leaves_the_environment_is_untrusted(tmp_path):
    site, bin_dir, dist = wheel(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    for name in rt.LOAD_ORDER:
        (outside / name).write_bytes((bin_dir / name).read_bytes())      # same bytes, same sizes as the RECORD
        (bin_dir / name).unlink()
    bin_dir.rmdir()
    _dir_link(bin_dir, outside)
    with pytest.raises(rt.CublasUntrusted, match="outside"):
        rt.locate_cublas(distribution=dist, roots=[site])


# -- preloading (fake libraries: the logic, never a real LoadLibrary) -------------------------------------------

_handles = itertools.count(0x1000, 0x1000)


class FakeFunction:
    def __init__(self, lib: FakeLib) -> None:
        self.lib, self.argtypes, self.restype = lib, None, None

    def __call__(self, kind, ref):
        ref._obj.value = self.lib.version[kind]          # byref(c_int)._obj is the c_int
        return self.lib.status


class FakeLib:
    def __init__(self, exports, version=rt.CUBLAS_VERSION, status=0) -> None:
        self._handle = next(_handles)
        self.exports, self.version, self.status = set(exports), version, status

    def __getattr__(self, name):
        if name.startswith("_") or name not in self.exports:
            raise AttributeError(f"function {name!r} not found")
        return FakeFunction(self)


class Loader:
    """Stands in for ctypes.WinDLL + GetModuleHandleW and records what was loaded, in order."""

    def __init__(self, *, fail=(), exports=None, versions=None, status=0, foreign=()) -> None:
        self.loaded: list[str] = []
        self.libs: dict[str, FakeLib] = {}
        self.fail, self.foreign, self.status = set(fail), set(foreign), status
        self.exports = exports or {rt.CUBLASLT_DLL: rt.CUBLASLT_EXPORTS, rt.CUBLAS_DLL: rt.CUBLAS_EXPORTS}
        self.versions = versions or {}

    def __call__(self, path: str):
        self.loaded.append(path)
        name = Path(path).name
        if name in self.fail:
            raise OSError(126, "The specified module could not be found")
        lib = FakeLib(self.exports[name], self.versions.get(name, rt.CUBLAS_VERSION), self.status)
        self.libs[name.lower()] = lib
        return lib

    def handle(self, name: str):
        if name in self.foreign:
            return 0xDEAD0000                               # another copy with this name was loaded first
        lib = self.libs.get(name.lower())
        return lib._handle if lib else None


def _paths(tmp_path: Path) -> tuple[Path, ...]:
    return tuple(tmp_path / "bin" / name for name in rt.LOAD_ORDER)


def test_the_dlls_are_preloaded_by_absolute_path_lt_first_and_the_version_is_checked(tmp_path):
    loader = Loader()
    runtime = rt.load_cublas(_paths(tmp_path), load=loader, module_handle=loader.handle)
    assert loader.loaded == [str(tmp_path / "bin" / "cublasLt64_12.dll"), str(tmp_path / "bin" / "cublas64_12.dll")]
    assert all(Path(p).is_absolute() for p in loader.loaded)
    assert runtime.version == (12, 9, 2) and runtime.dlls == _paths(tmp_path) and runtime.directory == tmp_path / "bin"


def test_paths_in_another_order_or_another_set_are_refused_before_anything_loads(tmp_path):
    loader = Loader()
    for paths in (tuple(reversed(_paths(tmp_path))), _paths(tmp_path)[:1], (*_paths(tmp_path), tmp_path / "x.dll")):
        with pytest.raises(rt.CublasUntrusted):
            rt.load_cublas(paths, load=loader, module_handle=loader.handle)
    assert loader.loaded == []


@pytest.mark.parametrize("name", rt.LOAD_ORDER)
def test_a_dll_that_windows_cannot_load_is_load_failed_and_unknown(tmp_path, name):
    loader = Loader(fail={name})
    with pytest.raises(rt.CublasLoadFailed) as err:
        rt.load_cublas(_paths(tmp_path), load=loader, module_handle=loader.handle)
    assert err.value.code == "CUBLAS_LOAD_FAILED" and gpu_probe.classify(False, err.value.code) == "UNKNOWN"


@pytest.mark.parametrize("loader_kwargs", [
    {"exports": {rt.CUBLASLT_DLL: rt.CUBLASLT_EXPORTS, rt.CUBLAS_DLL: rt.CUBLAS_EXPORTS[1:]}},   # a renamed DLL
    {"exports": {rt.CUBLASLT_DLL: (), rt.CUBLAS_DLL: rt.CUBLAS_EXPORTS}},
    {"versions": {rt.CUBLAS_DLL: (12, 4, 5)}},                                                    # another cuBLAS
    {"versions": {rt.CUBLASLT_DLL: (11, 11, 3)}},
    {"status": 7},                                                                                # the query fails
])
def test_a_dll_without_the_exports_or_with_another_version_is_symbol_mismatch_and_unknown(tmp_path, loader_kwargs):
    loader = Loader(**loader_kwargs)
    with pytest.raises(rt.CublasSymbolMismatch) as err:
        rt.load_cublas(_paths(tmp_path), load=loader, module_handle=loader.handle)
    assert err.value.code == "CUBLAS_SYMBOL_MISMATCH" and gpu_probe.classify(False, err.value.code) == "UNKNOWN"


def test_another_copy_already_loaded_under_the_same_name_is_untrusted(tmp_path):
    loader = Loader(foreign={rt.CUBLAS_DLL})
    with pytest.raises(rt.CublasUntrusted, match="already loaded"):
        rt.load_cublas(_paths(tmp_path), load=loader, module_handle=loader.handle)


def test_locating_and_preloading_change_no_path_cuda_path_or_dll_directory(tmp_path, monkeypatch):
    site, _bin, dist = wheel(tmp_path)
    if hasattr(os, "add_dll_directory"):
        def no_dll_directory(path):
            raise AssertionError("the runtime must not add a DLL directory")

        monkeypatch.setattr(os, "add_dll_directory", no_dll_directory)
    before = dict(os.environ)
    loader = Loader()
    rt.load_cublas(rt.locate_cublas(distribution=dist, roots=[site]), load=loader, module_handle=loader.handle)
    assert dict(os.environ) == before


def test_outside_windows_the_gpu_runtime_is_unsupported_and_unknown(monkeypatch):
    monkeypatch.setattr(rt.sys, "platform", "linux")
    with pytest.raises(rt.GpuRuntimeUnsupported) as err:
        rt.prepare_cublas()
    assert gpu_probe.classify(False, err.value.code) == "UNKNOWN"


# -- the real pinned wheel (Windows with the asr-gpu extra only) --------------------------------------------------


def _installed(name: str) -> bool:
    try:
        metadata.distribution(name)
        return True
    except metadata.PackageNotFoundError:
        return False


@pytest.mark.skipif(sys.platform != "win32" or not _installed(rt.CUBLAS_DIST),
                    reason="needs Windows and the asr-gpu extra (uv sync --extra asr --extra asr-gpu)")
def test_the_real_pinned_cublas_preloads_from_this_venv_without_changing_the_environment():
    code = textwrap.dedent("""
        import ctypes, json, os, sys
        names = ("PATH", "CUDA_PATH")
        before = {k: os.environ.get(k) for k in names}
        from factory.backend.asr.gpu_runtime import environment_roots, prepare_cublas
        runtime = prepare_cublas()
        k32 = ctypes.WinDLL("kernel32")
        k32.GetModuleHandleW.argtypes, k32.GetModuleHandleW.restype = [ctypes.c_wchar_p], ctypes.c_void_p
        k32.GetModuleFileNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint32]
        def loaded_from(name):
            buf = ctypes.create_unicode_buffer(32768)
            k32.GetModuleFileNameW(k32.GetModuleHandleW(name), buf, 32768)
            return buf.value
        print(json.dumps({"version": runtime.version, "dlls": [str(p) for p in runtime.dlls],
                          "loaded": [loaded_from(p.name) for p in runtime.dlls],
                          "roots": [str(r) for r in environment_roots()],
                          "env_same": before == {k: os.environ.get(k) for k in names},
                          "nvrtc_loaded": bool(k32.GetModuleHandleW("nvrtc64_120_0.dll")),
                          "ctranslate2_imported": "ctranslate2" in sys.modules}))
    """)
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, cwd=ROOT)
    assert done.returncode == 0, done.stderr
    report = json.loads(done.stdout.strip().splitlines()[-1])
    assert report["version"] == [12, 9, 2] and report["env_same"] is True
    assert [Path(p).name for p in report["dlls"]] == ["cublasLt64_12.dll", "cublas64_12.dll"]
    assert [os.path.normcase(p) for p in report["loaded"]] == [os.path.normcase(p) for p in report["dlls"]]
    assert any(Path(report["dlls"][0]).is_relative_to(Path(r).resolve()) for r in report["roots"])
    assert report["nvrtc_loaded"] is False and report["ctranslate2_imported"] is False
