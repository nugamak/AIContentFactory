"""Reclaim only verified copies of a completed, offline Studio delivery.

A successful AICall may still rely on received-*.mp4 to build its first source.
Never infer completion from an expired lease or the presence of a source alone.
"""
import hashlib
import os
import re
import stat
from contextlib import ExitStack
from datetime import timedelta
from pathlib import Path

from sqlalchemy import Engine, select

from factory.backend.core.ids import sha256_hex, utcnow
from factory.backend.database.base import write_transaction
from factory.backend.database.models import Artifact, Job
from factory.backend.pipeline.storage import MediaPaths, ULID_RE
from factory.backend.settings import Settings
from factory.backend.workers import progress


def _plain(root: Path, path: Path, *, directory=False):
    """Check each component before opening its child, including Windows junctions."""
    current = root
    for part in path.relative_to(root).parts:
        current /= part
        info = current.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("redirected path")
        if current == path and not directory:
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not info.st_ino:
                raise ValueError("not a private file")
            return info
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("not a directory")


def _pins(conn, job_id, paths, cutoff):
    # Reuse Studio's complete account/plan/operation/rights/edit checks on both sides of hashing.
    from factory.backend.services import social_daily, studio_muse as studio

    job = conn.execute(select(Job.__table__).where(Job.id == job_id)).one_or_none()
    if (not job or job.stage != studio.STAGE or job.state != "COMPLETED" or not job.finished_at
            or job.finished_at > cutoff or any(v is not None for v in (
                job.lease_owner, job.lease_token, job.lease_expires_at, job.last_error, job.error_class))):
        return None
    data = job.result or {}
    if (set(data) != {"phase", "source_id", "source_sha256", "review", "master"} or data["phase"] != "READY"
            or data["source_id"] != job_id or not ULID_RE.fullmatch(job.account_id or "")
            or social_daily._account(conn, job.payload["slug"]) != job.account_id):
        return None
    studio._check_result(conn, job.account_id, job, data)
    call = studio._call(conn, job.account_id, job.id)
    if (call.request_id != call.id or not call.finished_at or call.error_class is not None
            or (call.actual_cost_micros, call.actual_cost_currency) != (0, "USD")):
        return None
    source = paths.source_rel_path(job_id, ".mp4")
    master = paths.run_rel_path(data["review"]["run_id"], data["master"]["id"], ".mp4")
    rows = []
    for key, rel in ((job_id, source), (data["master"]["id"], master)):
        row = conn.execute(select(Artifact.size_bytes, Artifact.sha256).where(
            Artifact.account_id == job.account_id, Artifact.id == key, Artifact.rel_path == rel)).one()
        if not row.size_bytes or row.size_bytes < 1:
            return None
        rows.append((paths.root / job.account_id / rel, row.size_bytes, row.sha256))
    return job.payload, data, job.finished_at, call.id, call.provider_meta, rows


def _stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _hold(stack, path, info, *, disposable=False):
    """Hold the same file from before hashing through the last identity check."""
    if os.name == "nt":
        import msvcrt
        import win32con
        import win32file

        # Deny writes and replacements, even those preserving length and mtime.
        access = win32con.GENERIC_READ | (win32con.DELETE if disposable else 0)
        handle = win32file.CreateFile(str(path), access, win32file.FILE_SHARE_READ, None,
                                      win32file.OPEN_EXISTING, win32file.FILE_FLAG_OPEN_REPARSE_POINT, None)
        fd = msvcrt.open_osfhandle(int(handle), os.O_BINARY | os.O_RDONLY)
        handle.Detach()  # the CRT owns the handle now
    else:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    stream = stack.enter_context(os.fdopen(fd, "rb"))
    if not os.path.samestat(info, os.fstat(fd)):
        raise ValueError("file changed while opening")
    return stream


def _matches(stream, digest):
    return hashlib.file_digest(stream, "sha256").hexdigest() == digest


def _discard(root, path, stream, stamp):
    if os.name == "nt":
        import msvcrt
        import win32file

        if _stamp(_plain(root, path)) != stamp:
            return False
        win32file.SetFileInformationByHandle(msvcrt.get_osfhandle(stream.fileno()), win32file.FileDispositionInfo, True)
    else:
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            info = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
            if _stamp(info) != stamp or _stamp(_plain(root, path)) != stamp:
                return False
            os.unlink(path.name, dir_fd=directory)
        finally:
            os.close(directory)
    return True


def sweep(settings: Settings, engine: Engine, job_id: str, attempt: Path) -> int:
    """One old attempt. The caller isolates errors, including Windows sharing violations."""
    if not re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{8}", attempt.name) or not ULID_RE.fullmatch(job_id):
        return 0
    root = settings.data_dir.absolute()
    if root.resolve(strict=True) != root or attempt.absolute() != root / "temp" / job_id / attempt.name:
        return 0
    attempt = attempt.absolute()
    _plain(root, attempt, directory=True)
    names = {p.name for p in attempt.iterdir()}
    if not any(n == "signal.mp4" or re.fullmatch(r"received-[0-9a-f]{16}\.mp4", n) for n in names):
        return 0
    cutoff = utcnow() - timedelta(seconds=max(60, settings.lease_ttl_s))
    marker = attempt / progress.FILE_NAME
    mark = _plain(root, marker)
    observed = progress.read_progress(marker)
    if not observed or observed.stage != "creative.studio.muse_mock" or observed.execution.job_id != job_id:
        return 0
    token = observed.execution.lease_token
    if not ULID_RE.fullmatch(token) or token[:8] != attempt.name:
        return 0
    suffix = sha256_hex(token.encode())[:16]
    candidates = {}
    for name in ("signal.mp4", f"received-{suffix}.mp4"):
        if name in names:
            path = attempt / name
            info = _plain(root, path)
            # Even an empty simulator MP4 header can survive an interrupted write.
            if info.st_size > 48 and info.st_mtime <= cutoff.timestamp():
                candidates[path] = info
    if not candidates:
        return 0
    _plain(root, root / "media", directory=True)
    paths = MediaPaths(root / "media")
    with engine.connect() as conn:
        pins = _pins(conn, job_id, paths, cutoff)
    if not pins:
        return 0
    source, master = pins[-1]
    with ExitStack() as stack:
        checked = {marker: _stamp(mark)}
        copies = {}
        for path, info in candidates.items():
            if info.st_size == source[1]:
                stream = _hold(stack, path, info, disposable=True)
                if _matches(stream, source[2]):
                    copies[path] = stream
                    checked[path] = _stamp(info)
        if not copies:
            return 0
        for path, size, digest in (source, master):
            info = _plain(root, path)
            if info.st_size != size or not _matches(_hold(stack, path, info), digest):
                return 0
            checked[path] = _stamp(info)
        # Re-read the complete binding after hashing, under the short SQLite writer fence.
        with write_transaction(engine) as conn:
            if _pins(conn, job_id, paths, cutoff) != pins:
                return 0
            if any(_stamp(_plain(root, path)) != stamp for path, stamp in checked.items()):
                return 0
            removed = [_discard(root, path, stream, checked[path]) for path, stream in copies.items()]
            return int(any(removed))
