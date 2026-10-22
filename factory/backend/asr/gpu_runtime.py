"""The Windows GPU runtime of the proven ASR path: cuBLAS 12 from the pinned wheel, preloaded by absolute path.

DECISIONS S1.2c-CUBLAS. Proven on this machine (S1.2c preflight, 2026-10-22) for CTranslate2 4.8.3 on Windows:
cuBLAS 12 is required; cuDNN is not (that wheel is built without it) and neither is a system CUDA Toolkit;
NVRTC was never loaded. ctranslate2.dll loads ``cublas64_12.dll`` by name the first time it runs a GPU kernel,
so ``os.add_dll_directory`` does not reach it, and a missing library shows only as an error on that first call
(after which a second GPU call in the same process can hang). A DLL that is already loaded is reused by name,
so ``prepare_cublas()`` loads the pinned ``cublasLt64_12.dll`` and then ``cublas64_12.dll`` by absolute path
first. Nothing process-wide changes: no PATH, no CUDA_PATH, no SetDllDirectory.

Call it in the process that will use the GPU, before ``import ctranslate2``. This module imports nothing heavy.

Errors (``code``)::

    CUBLAS_MISSING           the pinned package, or one of its two DLLs, is not installed              (definitive)
    CUBLAS_UNTRUSTED         a runtime is there but not the pinned one: another version, a size that differs
                             from the wheel's RECORD, no RECORD, outside this environment, or another copy of
                             the DLL already loaded in the process
    CUBLAS_LOAD_FAILED       Windows cannot load the pinned DLL
    CUBLAS_SYMBOL_MISMATCH   it loads but lacks an export CTranslate2 uses or reports another cuBLAS version
    GPU_RUNTIME_UNSUPPORTED  not Windows (the GPU path is proven on Windows only)

Only CUBLAS_MISSING may count as a definitive "no" for the GPU probe; every other code stays UNKNOWN.
The RECORD check is by size: the DLLs are 0.7 GB, hashing them on every probe would cost seconds, and the
export + version checks already reject a renamed or foreign DLL before CTranslate2 touches it.
"""

from __future__ import annotations

import ctypes
import os
import sys
import sysconfig
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Any

from factory.backend.asr.models import confined

CUBLAS_DIST = "nvidia-cublas-cu12"
CUBLAS_DIST_VERSION = "12.9.2.10"                 # pyproject.toml, extra asr-gpu
CUBLAS_VERSION = (12, 9, 2)                       # what both libraries of that wheel report (preflight)
CUBLAS_BIN = "nvidia/cublas/bin"
CUBLASLT_DLL = "cublasLt64_12.dll"
CUBLAS_DLL = "cublas64_12.dll"
LOAD_ORDER = (CUBLASLT_DLL, CUBLAS_DLL)           # cublas64_12.dll imports cublasLt64_12.dll
# The cuBLAS functions ctranslate2.dll 4.8.3 looks up (its import strings, S1.2c preflight).
CUBLAS_EXPORTS = ("cublasCreate_v2", "cublasDestroy_v2", "cublasGemmEx", "cublasGemmStridedBatchedEx",
                  "cublasGetMathMode", "cublasGetProperty", "cublasGetStatusName", "cublasSetStream_v2",
                  "cublasSgemmStridedBatched", "cublasSgemm_v2")
CUBLASLT_EXPORTS = ("cublasLtCreate", "cublasLtDestroy", "cublasLtGetProperty", "cublasLtMatmul")
CTRANSLATE2_DIST = "ctranslate2"
CTRANSLATE2_VERSION = "4.8.3"                     # pyproject.toml, extra asr: the only version proven on this GPU path

CUBLAS_MISSING = "CUBLAS_MISSING"
CUBLAS_UNTRUSTED = "CUBLAS_UNTRUSTED"
CUBLAS_LOAD_FAILED = "CUBLAS_LOAD_FAILED"
CUBLAS_SYMBOL_MISMATCH = "CUBLAS_SYMBOL_MISMATCH"
GPU_RUNTIME_UNSUPPORTED = "GPU_RUNTIME_UNSUPPORTED"


class GpuRuntimeError(Exception):
    code = "GPU_RUNTIME_ERROR"


class CublasMissing(GpuRuntimeError):
    code = CUBLAS_MISSING


class CublasUntrusted(GpuRuntimeError):
    code = CUBLAS_UNTRUSTED


class CublasLoadFailed(GpuRuntimeError):
    code = CUBLAS_LOAD_FAILED


class CublasSymbolMismatch(GpuRuntimeError):
    code = CUBLAS_SYMBOL_MISMATCH


class GpuRuntimeUnsupported(GpuRuntimeError):
    code = GPU_RUNTIME_UNSUPPORTED


@dataclass(frozen=True)
class CublasRuntime:
    directory: Path
    dlls: tuple[Path, ...]                        # absolute, in load order
    version: tuple[int, int, int]


_LOADED: list[Any] = []                           # the libraries stay referenced for the life of the process


def environment_roots() -> tuple[Path, ...]:
    """Where this interpreter's environment installs packages (the project venv's site-packages)."""
    paths = sysconfig.get_paths()
    return tuple(dict.fromkeys(Path(paths[key]) for key in ("purelib", "platlib") if paths.get(key)))


def locate_cublas(*, distribution: Callable[[str], Any] = metadata.distribution,
                  roots: Iterable[Path] | None = None) -> tuple[Path, ...]:
    """The pinned DLLs in load order, found through the package metadata and checked against the wheel's RECORD
    and the environment. Loads nothing."""
    try:
        dist = distribution(CUBLAS_DIST)
    except metadata.PackageNotFoundError:
        raise CublasMissing(f"{CUBLAS_DIST} is not installed (uv sync --extra asr --extra asr-gpu)") from None
    if dist.version != CUBLAS_DIST_VERSION:
        raise CublasUntrusted(f"{CUBLAS_DIST} {dist.version} is installed; the pin is {CUBLAS_DIST_VERSION}")
    record = {str(entry).replace("\\", "/"): entry for entry in (dist.files or ())}
    if not record:
        raise CublasUntrusted(f"{CUBLAS_DIST} has no RECORD to check its files against")
    roots = tuple(environment_roots() if roots is None else roots)
    paths = []
    for name in LOAD_ORDER:
        entry = record.get(f"{CUBLAS_BIN}/{name}")
        if entry is None:
            raise CublasUntrusted(f"the RECORD of {CUBLAS_DIST} does not list {name}")
        path = Path(dist.locate_file(entry))
        if not os.path.lexists(path):
            raise CublasMissing(f"{name} of {CUBLAS_DIST} is not on disk")
        if not path.is_absolute() or not any(confined(path, root) for root in roots):
            raise CublasUntrusted(f"{name} resolves outside this environment")
        if not path.is_file() or entry.size is None or path.stat().st_size != entry.size:
            raise CublasUntrusted(f"{name} is not the file its wheel installed (size)")
        paths.append(path.resolve())
    return tuple(paths)


def _load_library(path: str) -> Any:
    return ctypes.WinDLL(path)                    # LoadLibraryExW with this absolute path; no search path changes


def _module_handle(name: str) -> int | None:
    get = ctypes.WinDLL("kernel32", use_last_error=True).GetModuleHandleW
    get.argtypes = [ctypes.c_wchar_p]
    get.restype = ctypes.c_void_p
    return get(name)


def _require_exports(name: str, lib: Any, exports: Sequence[str]) -> None:
    missing = [export for export in exports if not hasattr(lib, export)]
    if missing:
        raise CublasSymbolMismatch(f"{name} does not export {', '.join(missing)}")


def _version(name: str, lib: Any, function: str) -> tuple[int, int, int]:
    get = getattr(lib, function)
    get.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
    get.restype = ctypes.c_int
    parts = []
    for kind in (0, 1, 2):                        # libraryPropertyType: MAJOR_VERSION, MINOR_VERSION, PATCH_LEVEL
        value = ctypes.c_int(-1)
        if get(kind, ctypes.byref(value)) != 0:
            raise CublasSymbolMismatch(f"{function} of {name} failed")
        parts.append(value.value)
    return parts[0], parts[1], parts[2]


def load_cublas(paths: Sequence[Path], *, load: Callable[[str], Any] = _load_library,
                module_handle: Callable[[str], int | None] = _module_handle) -> CublasRuntime:
    """Preload ``paths`` (from ``locate_cublas``) in order by absolute path, then check that a by-name lookup finds
    exactly these modules, that they export what CTranslate2 calls and that both report the pinned version."""
    if [Path(p).name.lower() for p in paths] != [name.lower() for name in LOAD_ORDER]:
        raise CublasUntrusted(f"the cuBLAS runtime must be exactly {', '.join(LOAD_ORDER)}, in that order")
    libs: dict[str, Any] = {}
    for name, path in zip(LOAD_ORDER, paths, strict=True):
        try:
            lib = load(str(path))
        except OSError as exc:
            raise CublasLoadFailed(f"{name} cannot be loaded (WinError {getattr(exc, 'winerror', None)})") from None
        _LOADED.append(lib)
        if module_handle(name) != lib._handle:
            raise CublasUntrusted(f"another {name} is already loaded in this process")
        libs[name] = lib
    _require_exports(CUBLASLT_DLL, libs[CUBLASLT_DLL], CUBLASLT_EXPORTS)
    _require_exports(CUBLAS_DLL, libs[CUBLAS_DLL], CUBLAS_EXPORTS)
    for name, function in ((CUBLASLT_DLL, "cublasLtGetProperty"), (CUBLAS_DLL, "cublasGetProperty")):
        version = _version(name, libs[name], function)
        if version != CUBLAS_VERSION:
            raise CublasSymbolMismatch(f"{name} reports cuBLAS {'.'.join(map(str, version))}, "
                                       f"not {'.'.join(map(str, CUBLAS_VERSION))}")
    return CublasRuntime(Path(paths[0]).parent, tuple(Path(p) for p in paths), CUBLAS_VERSION)


def prepare_cublas() -> CublasRuntime:
    """Locate and preload the pinned cuBLAS (Windows). Raises a GpuRuntimeError; never changes PATH or CUDA_PATH."""
    if sys.platform != "win32":
        raise GpuRuntimeUnsupported(f"the GPU runtime is proven on Windows only, not on {sys.platform}")
    return load_cublas(locate_cublas())
