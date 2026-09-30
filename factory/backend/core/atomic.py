"""Atomic file writes (spec §72): .tmp -> close -> validate -> sha256 -> os.replace.

The caller marks a stage COMPLETE only after write_atomic / finalize_atomic
returned. A crash at any point leaves either the old file or a *.tmp file,
never a half-written final file; crash recovery deletes stale *.tmp files.
"""

from __future__ import annotations

import hashlib
import os
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

TMP_SUFFIX = ".tmp"
_CHUNK = 1024 * 1024


def tmp_path_for(final: Path) -> Path:
    return final.with_name(final.name + TMP_SUFFIX)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def replace_with_retry(src: Path, dst: Path, *, attempts: int = 10, delay_s: float = 0.2) -> None:
    """os.replace, retried on PermissionError.

    On Windows an antivirus scanner or the search indexer can hold a freshly
    closed file for a moment (report section AJ).
    """
    for attempt in range(1, attempts + 1):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == attempts:
                raise
            time.sleep(delay_s * attempt)


def finalize_atomic(tmp: Path, final: Path, *, validate: Callable[[Path], None] | None = None) -> str:
    """Validate a closed temp file, hash it and move it into place. Returns sha256.

    Use this when another program (e.g. ffmpeg) wrote ``tmp``. If validation
    fails, the temp file is deleted and the error propagates.
    """
    try:
        if validate is not None:
            validate(tmp)
        digest = sha256_file(tmp)
        replace_with_retry(tmp, final)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return digest


@contextmanager
def atomic_writer(final: Path, *, validate: Callable[[Path], None] | None = None) -> Iterator[BinaryIO]:
    """Write ``final`` atomically from Python code::

        with atomic_writer(path) as fh:
            fh.write(data)

    The sha256 of the finished file is available afterwards as ``fh.sha256``.
    """
    final.parent.mkdir(parents=True, exist_ok=True)
    tmp = tmp_path_for(final)
    fh = tmp.open("wb")
    try:
        yield fh
        fh.flush()
        os.fsync(fh.fileno())
    except BaseException:
        fh.close()
        tmp.unlink(missing_ok=True)
        raise
    fh.close()
    fh.sha256 = finalize_atomic(tmp, final, validate=validate)  # type: ignore[attr-defined]


def write_atomic(final: Path, data: bytes, *, validate: Callable[[Path], None] | None = None) -> str:
    with atomic_writer(final, validate=validate) as fh:
        fh.write(data)
    return fh.sha256  # type: ignore[attr-defined]
