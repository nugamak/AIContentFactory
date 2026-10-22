"""Local model files without a runtime download (S1 plan AR-2, DECISIONS ASR-PKG-01 condition 5).

A worker loads a model only from ``<models_dir>/<role>/<revision[:12]>/``, written by the explicit
prepare-model step (``asr.prepare_model``) together with a ``manifest.json``. This module never touches the
network and never downloads: it checks that the directory is exactly the pinned repo + revision, that it holds
the pinned files and nothing else besides the manifest, and that every pinned file has the pinned size AND
sha256. A pin without sizes and hashes, or without a file the runtime needs (``missing_required``), is refused:
a model that is not fully pinned is never trusted.

Secure by default: ``validate_local_model`` verifies every pinned sha256 unless the caller passes
``verify_hashes=False`` explicitly, and then the result says so (``hashes_verified`` is False and its
identity carries no integrity hash). Everything it touches stays under the models root: the role is a single
plain path component, and the directory, the manifest and every file must resolve (symlinks and Windows
junctions followed) to a place under it. ``open_for_reading`` / ``opened_within`` apply the same rule to an
open handle, for input that may change while it is read (prepare-model's source directory).
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

from factory.backend.asr.backend import ModelInvalid, ModelNotPinned, ModelNotPrepared
from factory.backend.asr.config import MODEL_ROLE_PATTERN, ModelPin, is_model_role

MANIFEST_NAME = "manifest.json"
REVISION_DIR_CHARS = 12
CHUNK = 8 * 1024 * 1024
# Every pinned model carries these (S1.2c): CTranslate2 needs model.bin, config.json and a vocabulary, and
# without tokenizer.json faster-whisper would fetch a tokenizer from the Hub when the model loads.
REQUIRED_FILES = ("config.json", "model.bin", "tokenizer.json")
VOCABULARY_FILES = ("vocabulary.json", "vocabulary.txt")
# Without it faster-whisper falls back to 80 mel bins, but the large-v3 family is fed 128.
FEATURE_CONFIG = "preprocessor_config.json"
FEATURE_CONFIG_REPOS = frozenset({"dropbox-dash/faster-whisper-large-v3-turbo"})


@dataclass(frozen=True)
class LocalModel:
    role: str
    directory: Path
    repo: str
    revision: str
    files: dict[str, dict[str, Any]]            # name -> {"size_bytes", "sha256"} (the pin the files were checked against)
    hashes_verified: bool = False               # True only if every pinned sha256 was checked against the disk bytes

    def identity(self) -> dict[str, Any]:
        """The model identity recorded in the transcript producer. The integrity hashes are present only when
        they were verified against the disk; an unverified model never claims them."""
        identity: dict[str, Any] = {"role": self.role, "repo": self.repo, "revision": self.revision,
                                    "hashes_verified": self.hashes_verified,
                                    "files_sha256": None, "model_bin_sha256": None}
        if self.hashes_verified:
            canonical = json.dumps(self.files, sort_keys=True, separators=(",", ":")).encode("utf-8")
            identity["files_sha256"] = hashlib.sha256(canonical).hexdigest()
            identity["model_bin_sha256"] = (self.files.get("model.bin") or {}).get("sha256")
        return identity


def _checked_role(role: object) -> str:
    if not is_model_role(role):
        raise ModelInvalid(f"model role {role!r} is not a single plain name ({MODEL_ROLE_PATTERN})")
    assert isinstance(role, str)
    return role


def confined(path: Path, root: Path) -> bool:
    """True if ``path`` resolves (symlinks / junctions followed; a missing tail is fine) under ``root``."""
    try:
        return Path(path).resolve().is_relative_to(Path(root).resolve())
    except (OSError, RuntimeError, ValueError):
        return False


@dataclass
class OpenedFile:
    """A file opened for reading and described from its open handle, the handle-level form of ``confined``: what
    the name points to later cannot change what was checked or what is read. ``location`` is where the OS says
    the opened object is (links and junctions resolved); ``regular`` and ``size`` come from the same handle."""

    file: BinaryIO
    location: Path
    regular: bool
    size: int


def _location_of(fd: int) -> Path:
    """Where the OS says the open file ``fd`` is: GetFinalPathNameByHandleW on Windows, /proc/self/fd on Linux."""
    if sys.platform == "win32":
        import ctypes
        import msvcrt

        get = ctypes.WinDLL("kernel32", use_last_error=True).GetFinalPathNameByHandleW
        get.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32]
        get.restype = ctypes.c_uint32
        buf = ctypes.create_unicode_buffer(32768)
        length = get(msvcrt.get_osfhandle(fd), buf, len(buf), 0)  # FILE_NAME_NORMALIZED | VOLUME_NAME_DOS
        if not 0 < length < len(buf):
            raise OSError(ctypes.get_last_error(), "GetFinalPathNameByHandleW failed")
        text = buf.value
        if text.startswith("\\\\?\\UNC\\"):
            text = "\\\\" + text[8:]
        elif text.startswith("\\\\?\\"):
            text = text[4:]
        return Path(text)
    if sys.platform.startswith("linux"):
        return Path(os.readlink(f"/proc/self/fd/{fd}"))
    raise OSError(f"the location of an open file cannot be read on {sys.platform}")


def open_for_reading(path: Path) -> OpenedFile:
    """Open ``path`` read-only and describe the opened object. Check it with ``opened_within``, then read only
    through ``file``: never open the name again (on Windows the open handle also stops the name from being
    renamed or replaced until it is closed)."""
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0))  # a FIFO never blocks
    try:
        info = os.fstat(fd)
        location = _location_of(fd)
        file = os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise
    return OpenedFile(file, location, stat.S_ISREG(info.st_mode), info.st_size)


def opened_within(opened: OpenedFile, admitted_root: Path) -> bool:
    """True when the opened object is a regular file located under ``admitted_root``: the root as it was resolved
    when it was admitted. It is not resolved again, so a root swapped for a link afterwards cannot move the check."""
    return opened.regular and opened.location.is_relative_to(admitted_root)


def model_dir(models_dir: Path, role: str, pin: ModelPin) -> Path:
    """``<models_dir>/<role>/<revision[:12]>``. The role is validated here too (this helper is public), and the
    result must stay under the models root even if a link on the way points elsewhere."""
    directory = Path(models_dir) / _checked_role(role) / pin.revision[:REVISION_DIR_CHARS]
    if not confined(directory, Path(models_dir)):
        raise ModelInvalid(f"model {role!r}: its directory resolves outside the models root")
    return directory


def _safe_name(name: str) -> bool:
    return bool(name) and name == Path(name).name and name not in (".", "..") and "\\" not in name and "/" not in name


def missing_required(pin: ModelPin) -> list[str]:
    """The files the runtime needs that ``pin`` does not list (empty when none is missing)."""
    missing = [name for name in REQUIRED_FILES if name not in pin.files]
    if not any(name in pin.files for name in VOCABULARY_FILES):
        missing.append(" or ".join(VOCABULARY_FILES))
    if pin.repo in FEATURE_CONFIG_REPOS and FEATURE_CONFIG not in pin.files:
        missing.append(FEATURE_CONFIG)
    return missing


def check_pin(role: object, pin: ModelPin) -> dict[str, dict[str, Any]]:
    """The pinned file table, or ModelInvalid / ModelNotPinned before anything on disk is read."""
    role = _checked_role(role)
    if not pin.complete:
        raise ModelNotPinned(f"model {role!r} is not fully pinned (every file needs a size and a sha256)")
    expected = {name: {"size_bytes": f.size_bytes, "sha256": f.sha256} for name, f in pin.files.items()}
    if not all(_safe_name(name) for name in expected):
        raise ModelInvalid(f"model {role!r}: a pinned file name is not a plain file name")
    if MANIFEST_NAME in expected:
        raise ModelInvalid(f"model {role!r}: {MANIFEST_NAME} is the preparation record, not a model file")
    missing = missing_required(pin)
    if missing:
        raise ModelNotPinned(f"model {role!r}: the pin lacks a file the runtime needs ({', '.join(missing)})")
    return expected


def _sha256(path: Path, check: Callable[[], None] | None) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(CHUNK):
            digest.update(chunk)
            if check is not None:
                check()
    return digest.hexdigest()


def validate_model_directory(role: str, pin: ModelPin, directory: Path, *, verify_hashes: bool = True,
                             check: Callable[[], None] | None = None) -> LocalModel:
    """The checks of ``validate_local_model`` on one directory: prepare-model runs them on its staging directory
    before that directory becomes visible, and the worker on the published one."""
    expected = check_pin(role, pin)
    directory = Path(directory)
    manifest_path = directory / MANIFEST_NAME
    if not directory.is_dir() or not manifest_path.is_file():
        raise ModelNotPrepared(f"model {role!r} is not prepared (run prepare-model); nothing is downloaded at runtime")
    root = directory.resolve()
    if not confined(manifest_path, root):
        raise ModelInvalid(f"model {role!r}: the manifest resolves outside the model directory")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ModelInvalid(f"model {role!r}: unreadable manifest ({type(exc).__name__})") from None
    if not isinstance(manifest, dict) or manifest.get("repo") != pin.repo or manifest.get("revision") != pin.revision:
        raise ModelInvalid(f"model {role!r}: the manifest is not for the pinned repo and revision")
    if manifest.get("files") != expected:
        raise ModelInvalid(f"model {role!r}: the manifest file table differs from the pin")
    # Only pinned files: an unpinned preprocessor_config.json, for one, would change what faster-whisper computes.
    extra = sorted(entry.name for entry in directory.iterdir()
                   if entry.name not in expected and entry.name != MANIFEST_NAME)
    if extra:
        raise ModelInvalid(f"model {role!r}: unpinned entries in the model directory "
                           f"({', '.join(map(repr, extra[:3]))})")
    for name, want in expected.items():
        path = directory / name
        if not path.is_file():
            raise ModelInvalid(f"model {role!r}: file {name} is missing")
        if not confined(path, root):
            raise ModelInvalid(f"model {role!r}: file {name} resolves outside the model directory")
        if path.stat().st_size != want["size_bytes"]:
            raise ModelInvalid(f"model {role!r}: file {name} has the wrong size")
        if verify_hashes and _sha256(path, check) != want["sha256"]:
            raise ModelInvalid(f"model {role!r}: file {name} has the wrong sha256")
    return LocalModel(role, directory, pin.repo, pin.revision, expected, hashes_verified=verify_hashes)


def validate_local_model(role: str, pin: ModelPin, models_dir: Path, *, verify_hashes: bool = True,
                         check: Callable[[], None] | None = None) -> LocalModel:
    """Raise ModelNotPinned / ModelNotPrepared / ModelInvalid, else describe the verified local model.

    ``verify_hashes=True`` (the default) checks every pinned sha256 against the disk bytes. Passing False is an
    explicit size-only inspection for tooling: the result has ``hashes_verified=False`` and is not runtime-safe.
    """
    check_pin(role, pin)                      # an unpinned model is refused before anything on disk is read
    return validate_model_directory(role, pin, model_dir(models_dir, role, pin), verify_hashes=verify_hashes,
                                    check=check)
