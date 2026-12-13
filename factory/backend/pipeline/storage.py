"""Factory-owned media paths and the upload manifest (S1 plan §6.2–§6.4).

Layout, by account id (never the slug)::

    <data>/media/<account_id>/staging/<upload_id>.json   manifest (RESERVED -> STAGED -> FINALIZED | FAILED)
    <data>/media/<account_id>/staging/<upload_id>.part   bytes while they arrive
    <data>/media/<account_id>/staging/<upload_id>.bin    the complete, hashed upload
    <data>/media/<account_id>/src/<upload_id><ext>       the immutable SOURCE_LOCAL file

Every name is generated here from ULIDs and an extension allowlist. The person's file name is
display metadata only and never becomes part of a path. Every path is resolved and checked to
stay under the media root.
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from factory.backend.core.atomic import write_atomic

ULID_RE = re.compile(r"^[0-9A-HJKMNP-TV-Z]{26}$")
# Container extensions S1 accepts for a local video source; anything else is stored as .bin.
SOURCE_EXTENSIONS = frozenset({".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".ts", ".mts"})
MAX_ORIGINAL_NAME = 255


def daily_cut_prefix(job_id: str) -> str:
    """Short, job-bound scratch prefix under temp/<job_id>/ for Windows path limits."""
    return f"cut-{job_id[-8:]}-"


class UploadState(StrEnum):
    RESERVED = "RESERVED"
    STAGED = "STAGED"
    FINALIZED = "FINALIZED"
    FAILED = "FAILED"            # terminal: the person reserves a new upload


class UnsafePath(ValueError):
    """A path would leave the media root."""


@dataclass
class Manifest:
    upload_id: str
    account_id: str
    state: str
    size: int
    original_name: str | None
    ext: str
    created_at: str                              # ISO 8601 UTC
    sha256: str | None = None
    staged_at: str | None = None
    finalized_run_id: str | None = None
    failed_reason: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def created(self) -> datetime:
        return datetime.fromisoformat(self.created_at)


def check_rel_path(rel_path: str) -> str:
    """Lexical check of a Factory-owned relative path, the same on every host OS.

    Internal paths are '/'-separated relative paths such as ``src/<ULID>.mp4``. Anything that would
    be unsafe or ambiguous under either the Windows or the POSIX path grammar is refused before the
    path is joined or resolved: a backslash (a separator on Windows, a file-name character on POSIX),
    a colon (drive letters such as ``C:``, NTFS alternate streams), a NUL, a leading ``/`` (POSIX
    absolute paths and ``//server/share``), and empty, ``.`` or ``..`` components. Dots inside a file
    name are fine.
    """
    if not rel_path or any(ch in rel_path for ch in ("\\", ":", "\x00")) or rel_path.startswith("/"):
        raise UnsafePath("not a safe relative media path")
    if any(part in ("", ".", "..") for part in rel_path.split("/")):
        raise UnsafePath("not a safe relative media path")
    return rel_path


def check_ulid(value: str, what: str = "id") -> str:
    if not ULID_RE.fullmatch(value or ""):
        raise UnsafePath(f"not a valid {what}")
    return value


def display_name(name: str | None) -> str | None:
    """The person's file name as inert display text: no control characters, bounded length."""
    if not name:
        return None
    cleaned = "".join(ch for ch in unicodedata.normalize("NFC", name) if unicodedata.category(ch)[0] != "C")
    cleaned = cleaned.strip()
    return cleaned[:MAX_ORIGINAL_NAME] or None


def source_extension(name: str | None) -> str:
    """The stored extension: the lower-cased suffix if it is on the allowlist, else '.bin'."""
    suffix = Path(name or "").suffix.lower()
    return suffix if suffix in SOURCE_EXTENSIONS else ".bin"


def _canonical_media_path(path: Path) -> Path:
    if os.name != "nt":
        return path.resolve()
    # Windows realpath(strict=False) can retain its extended prefix if a missing
    # parent appears between native lookups (winerror 3 becomes 2). Resolve an
    # existing ancestor strictly; append only components observed to be absent.
    try:
        return path.resolve(strict=True)
    except FileNotFoundError:
        if path == path.parent:
            raise
        try:
            path.lstat()
        except FileNotFoundError:
            return _canonical_media_path(path.parent) / path.name
        # The entry appeared concurrently or is a dangling reparse point.
        try:
            return path.resolve(strict=True)
        except FileNotFoundError as exc:
            raise UnsafePath("unresolved media path entry") from exc


class MediaPaths:
    def __init__(self, media_root: Path) -> None:
        self.root = _canonical_media_path(media_root.absolute())

    def _under_root(self, path: Path) -> Path:
        resolved = _canonical_media_path(path)
        if not resolved.is_relative_to(self.root):
            raise UnsafePath("path leaves the media root")
        return resolved

    def account_dir(self, account_id: str) -> Path:
        account = self.root / check_ulid(account_id, "account id")
        resolved = self._under_root(account)
        if resolved != account:
            raise UnsafePath("account directory resolves to another location")
        return resolved

    def staging_dir(self, account_id: str) -> Path:
        return self.account_dir(account_id) / "staging"

    def src_dir(self, account_id: str) -> Path:
        return self.account_dir(account_id) / "src"

    def manifest(self, account_id: str, upload_id: str) -> Path:
        return self.staging_dir(account_id) / f"{check_ulid(upload_id, 'upload id')}.json"

    def part(self, account_id: str, upload_id: str) -> Path:
        return self.staging_dir(account_id) / f"{check_ulid(upload_id, 'upload id')}.part"

    def staged(self, account_id: str, upload_id: str) -> Path:
        return self.staging_dir(account_id) / f"{check_ulid(upload_id, 'upload id')}.bin"

    def source_rel_path(self, upload_id: str, ext: str) -> str:
        if ext not in SOURCE_EXTENSIONS and ext != ".bin":
            raise UnsafePath("extension not allowed")
        return f"src/{check_ulid(upload_id, 'upload id')}{ext}"

    def run_rel_path(self, run_id: str, artifact_id: str, ext: str) -> str:
        """A run-owned artifact file (plan §3.2): ``runs/<run_id>/<artifact_id><ext>``, never reused."""
        if not re.fullmatch(r"\.[a-z0-9]{1,8}", ext):
            raise UnsafePath("extension not allowed")
        return f"runs/{check_ulid(run_id, 'run id')}/{check_ulid(artifact_id, 'artifact id')}{ext}"

    def resolve_rel(self, account_id: str, rel_path: str) -> Path:
        """An artifact's rel_path (stored in the database) as an absolute path under the account dir.

        The lexical check comes first (host-independent); the resolved containment check stays as
        defence in depth.
        """
        base = self.account_dir(account_id)
        path = self._under_root(base / check_rel_path(rel_path))
        if not path.is_relative_to(base):
            raise UnsafePath("artifact path leaves its account directory")
        return path

    def all_manifests(self) -> list[Path]:
        """Every manifest of every account (for the disk check's outstanding reservations)."""
        if not self.root.is_dir():
            return []
        return sorted(self.root.glob("*/staging/*.json"))


def read_manifest(path: Path) -> Manifest | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    return Manifest(**data)


def write_manifest(path: Path, manifest: Manifest) -> None:
    """Atomic replace (.tmp -> fsync -> os.replace). Only ever called under the upload's lock."""
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, json.dumps(asdict(manifest), ensure_ascii=False, sort_keys=True).encode("utf-8"))
