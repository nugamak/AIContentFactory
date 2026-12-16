"""Account-local producer evidence for a lossless, linear source. No media or rights decisions."""

from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from factory.backend.pipeline.storage import MediaPaths, check_ulid

ROLES = ("dialogue", "music", "sfx")
MAX_BYTES = 100 * 1024 * 1024
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Label = Annotated[str, Field(pattern=r"^[a-zA-Z0-9._-]{1,96}$")]


class StrictRecord(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Tracks(StrictRecord):
    dialogue: Digest
    music: Digest
    sfx: Digest


class Delivery(StrictRecord):
    # v1 fixes the clock and routing. No paths, offsets, gain, remapping or resampling.
    profile: Literal["linear-flac-48000-stereo-v1"]
    issuer: Label
    export_id: Label
    source_sha256: Digest
    samples: int = Field(gt=0, le=48000 * 600)
    tracks: Tracks


class Approval(StrictRecord):
    verifier: Literal["factory.stems/1"]
    account_id: str
    source_sha256: Digest
    manifest_sha256: Digest
    max_error_lsb24: int = Field(ge=0, le=2)


def require(ok: bool, reason: str) -> None:
    if not ok:
        raise ValueError(reason)


def _unique(pairs: list) -> dict:
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate key")
    return obj


def _read(path: Path, limit: int, expected: str | None = None, *, hash_only: bool = False) -> bytes:
    require(stat.S_ISREG(path.lstat().st_mode), "regular file required")
    with path.open("rb") as f:
        size = os.fstat(f.fileno()).st_size
        require(0 < size <= limit, "size")
        if hash_only:
            # Keep memory bounded for concurrent imports. Only the offline decoder needs the bytes.
            digest = hashlib.sha256()
            remaining = size
            while remaining:
                block = f.read(min(remaining, 1024 * 1024))
                require(bool(block), "truncated file")
                digest.update(block)
                remaining -= len(block)
            require(not f.read(1) and digest.hexdigest() == expected, "digest")
            return b""
        data = f.read(size + 1)
    require(len(data) == size, "changed size")
    if expected is not None:
        require(hashlib.sha256(data).hexdigest() == expected, "digest")
    return data


def _local(root: Path, *parts: str) -> Path:
    # Each part is a fixed name, a validated ID or a SHA-256. Reject redirected parents too.
    current = root
    for part in parts:
        current /= part
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        require(not stat.S_ISLNK(info.st_mode) and not (
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT), "redirect")
    return current


class Bundle:
    def __init__(self, paths: MediaPaths, account: str, sha: str):
        self.account = check_ulid(account)
        require(len(sha) == 64 and all(c in "0123456789abcdef" for c in sha), "source digest")
        self.sha = sha
        self.root = paths.root
        self.approval = _local(self.root.parent, "stem-approvals", account, sha + ".json")

    def file(self, name: str) -> Path:
        require(name in ("origin.json", "dialogue.flac", "music.flac", "sfx.flac"), "unknown member")
        return _local(self.root, self.account, "stems", self.sha, name)

    def delivery(self, pin: str) -> Delivery:
        raw = _read(self.file("origin.json"), 4096, pin)
        doc = Delivery.model_validate(json.loads(raw, object_pairs_hook=_unique))
        require(doc.source_sha256 == self.sha, "wrong source")
        digests = {getattr(doc.tracks, role) for role in ROLES}
        require(len(digests) == len(ROLES), "duplicate track")
        return doc

    def track(self, doc: Delivery, role: str, *, hash_only: bool = False) -> bytes:
        return _read(self.file(role + ".flac"), MAX_BYTES, getattr(doc.tracks, role), hash_only=hash_only)


def check_import(paths: MediaPaths, account: str, sha: str, source: Path) -> dict | None:
    """Snapshot for a NEW source only. Revalidate before any future use of the actual audio."""
    try:
        bundle = Bundle(paths, account, sha)
        if not bundle.approval.exists():
            if not bundle.file("origin.json").parent.exists():
                return None
            return {"status": "UNVERIFIED"}
        raw = _read(bundle.approval, 1024)
        pin = Approval.model_validate(json.loads(raw, object_pairs_hook=_unique))
        require((pin.account_id, pin.source_sha256) == (account, sha), "scope")
        doc = bundle.delivery(pin.manifest_sha256)
        _read(source, MAX_BYTES, sha, hash_only=True)
        for role in ROLES:
            bundle.track(doc, role, hash_only=True)
        require(_read(bundle.approval, 1024) == raw, "approval changed")
        return {"status": "RECORDED", "approval": pin.model_dump(), "delivery": doc.model_dump()}
    except (OSError, ValueError, RecursionError):
        return {"status": "UNVERIFIED"}
