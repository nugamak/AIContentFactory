"""Explicit model preparation: the only writer of the ASR model store (S1 plan AR-2, DECISIONS S1.2c-MODELS).

``factory asr prepare-model <role> --from-dir DIR | --download``. Workers never download: they load
``<models>/<role>/<revision[:12]>/`` only after ``models.validate_local_model`` accepted it. Preparation:

1. the pin must be complete and carry every file the runtime needs (``models.check_pin``);
2. a target that already validates is left alone, so repeating the command is a no-op; any other existing
   target is refused, never overwritten;
3. each pinned file, and nothing else, is copied from the source directory or fetched over HTTPS from the
   pinned repo at the pinned revision, into a fresh ``.<revision[:12]>.partial-<token>`` staging directory
   next to the target. A source file is opened once and judged by that open handle (a regular file whose real
   location is under the admitted source root, its size), then hashed and copied from the same handle, so a
   link swapped in after the check cannot lead outside. Size and sha256 are checked while the bytes are
   written, and a file that grows past its pinned size is cut off;
4. ``manifest.json`` is written, the staging directory passes the same checks the worker runs
   (``models.validate_model_directory``), is renamed to the target in one step and is validated once more
   where the worker reads it.

A failure removes the staging directory: a partial model is never visible under the target name. The source
directory is untrusted input (its own manifest is ignored); ``--from-dir`` never touches the network, and the
network mode sends no credentials.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from factory import __version__
from factory.backend.asr.backend import ModelInvalid, ModelNotPrepared
from factory.backend.asr.config import ModelPin
from factory.backend.asr.models import (
    CHUNK,
    MANIFEST_NAME,
    LocalModel,
    check_pin,
    confined,
    model_dir,
    open_for_reading,
    opened_within,
    validate_local_model,
    validate_model_directory,
)
from factory.backend.core.atomic import write_atomic
from factory.backend.core.ids import utcnow

HUB = "https://huggingface.co"
PARTIAL_MARK = ".partial-"
PREPARED = "PREPARED"
ALREADY_PREPARED = "ALREADY_PREPARED"

# (file name, its pinned {"size_bytes", "sha256"}, the staging path to create) -> the file, written and verified
Fill = Callable[[str, dict[str, Any], Path], None]


class ModelDownloadFailed(ModelNotPrepared):
    """The network mode could not fetch a pinned file; nothing was published."""


@dataclass(frozen=True)
class PrepareResult:
    status: str                    # PREPARED | ALREADY_PREPARED
    model: LocalModel


def _write_verified(role: str, name: str, want: dict[str, Any], chunks: Iterable[bytes], dest: Path) -> None:
    """Write ``chunks`` to the new file ``dest``, checking size and sha256 against the pin as the bytes arrive."""
    digest, size = hashlib.sha256(), 0
    with dest.open("xb") as out:                 # a fresh file: nothing that already exists is followed or reused
        for chunk in chunks:
            size += len(chunk)
            if size > want["size_bytes"]:
                raise ModelInvalid(f"model {role!r}: {name} is larger than its pinned size")
            digest.update(chunk)
            out.write(chunk)
        out.flush()
        os.fsync(out.fileno())
    if size != want["size_bytes"]:
        raise ModelInvalid(f"model {role!r}: {name} has the wrong size")
    if digest.hexdigest() != want["sha256"]:
        raise ModelInvalid(f"model {role!r}: {name} has the wrong sha256")


def _existing(role: str, pin: ModelPin, models_dir: Path, target: Path) -> LocalModel | None:
    """The valid model already at ``target``, None when nothing is there, ModelInvalid for anything else."""
    if not os.path.lexists(target):
        return None
    try:
        return validate_local_model(role, pin, models_dir)
    except (ModelNotPrepared, ModelInvalid) as exc:
        raise ModelInvalid(f"model {role!r}: {target} exists but is not a valid prepared model ({exc}); it is never "
                           "overwritten: remove it, then run prepare-model again") from None


def _publish(staging: Path, target: Path, *, attempts: int = 10, delay_s: float = 0.2) -> bool:
    """Rename ``staging`` to ``target`` in one step; False when ``target`` appeared meanwhile (another
    preparation). A Windows sharing violation (a scanner holding a fresh file) is retried like core.atomic."""
    for attempt in range(1, attempts + 1):
        try:
            os.rename(staging, target)           # Windows: fails if target exists; POSIX: replaces only an empty dir
            return True
        except FileExistsError:
            return False
        except PermissionError:
            if attempt == attempts:
                raise
            time.sleep(delay_s * attempt)
        except OSError:
            if os.path.lexists(target):          # POSIX: ENOTEMPTY
                return False
            raise
    return False


def _prepare(role: str, pin: ModelPin, models_dir: Path, source: Callable[[], AbstractContextManager[Fill]],
             kind: str) -> PrepareResult:
    expected = check_pin(role, pin)
    models_dir = Path(models_dir)
    # check_pin has validated role as a single component. Establish the parent
    # before resolving the missing revision during concurrent Windows imports.
    role_dir = models_dir / role
    if not os.path.lexists(role_dir):
        role_dir.mkdir(parents=True, exist_ok=True)
    target = model_dir(models_dir, role, pin)
    existing = _existing(role, pin, models_dir, target)
    if existing is not None:
        return PrepareResult(ALREADY_PREPARED, existing)         # idempotent: the source is not even opened
    staging = target.parent / f".{target.name}{PARTIAL_MARK}{secrets.token_hex(4)}"
    staging.mkdir()
    try:
        if not confined(staging, models_dir):
            raise ModelInvalid(f"model {role!r}: the staging directory resolves outside the models root")
        with source() as fill:
            for name, want in expected.items():
                fill(name, want, staging / name)
        manifest = {"repo": pin.repo, "revision": pin.revision, "files": expected, "source": kind,
                    "prepared_at": utcnow().isoformat(), "prepared_by": f"factory {__version__} prepare-model"}
        write_atomic(staging / MANIFEST_NAME, json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8"))
        validate_model_directory(role, pin, staging)              # the worker's checks, before anything is visible
        if not _publish(staging, target):
            existing = _existing(role, pin, models_dir, target)
            if existing is None:
                raise ModelInvalid(f"model {role!r}: {target} could not be published")
            return PrepareResult(ALREADY_PREPARED, existing)
        return PrepareResult(PREPARED, validate_local_model(role, pin, models_dir))
    finally:
        if os.path.lexists(staging):
            shutil.rmtree(staging, ignore_errors=True)


def prepare_from_dir(role: str, pin: ModelPin, models_dir: Path, source: Path) -> PrepareResult:
    """Import the pinned files from an already downloaded directory (no network). Every file is verified again,
    through the one handle it was opened with."""
    source = Path(source)

    @contextmanager
    def opened() -> Iterator[Fill]:
        if not source.is_dir():
            raise ModelInvalid(f"model {role!r}: the source {source} is not a directory")
        root = source.resolve()  # the admitted root: every file must be found under it, by its open handle

        def fill(name: str, want: dict[str, Any], dest: Path) -> None:
            # Open first, then judge the opened object itself; never check a name and reopen it (TOCTOU).
            try:
                opened = open_for_reading(source / name)
            except FileNotFoundError:
                raise ModelInvalid(f"model {role!r}: the source has no file {name}") from None
            except OSError as exc:
                raise ModelInvalid(f"model {role!r}: the source file {name} cannot be opened "
                                   f"({type(exc).__name__})") from None
            with opened.file as fh:
                if not opened.regular:
                    raise ModelInvalid(f"model {role!r}: the source file {name} is not a regular file")
                if not opened_within(opened, root):
                    raise ModelInvalid(f"model {role!r}: the source file {name} resolves outside the source directory")
                if opened.size != want["size_bytes"]:
                    raise ModelInvalid(f"model {role!r}: the source file {name} has the wrong size")
                _write_verified(role, name, want, iter(lambda: fh.read(CHUNK), b""), dest)

        yield fill

    return _prepare(role, pin, models_dir, opened, "directory")


def _https_only(request: httpx.Request) -> None:
    if request.url.scheme != "https":
        raise ModelDownloadFailed(f"refusing a non-HTTPS request to {request.url.host}")


def prepare_from_hub(role: str, pin: ModelPin, models_dir: Path, *,
                     transport: httpx.BaseTransport | None = None) -> PrepareResult:
    """Fetch the pinned files of the pinned repo at the pinned revision from the Hugging Face Hub (HTTPS only, at
    most 5 redirects, no credentials) and verify every byte before anything is published."""

    @contextmanager
    def opened() -> Iterator[Fill]:
        with httpx.Client(transport=transport, follow_redirects=True, max_redirects=5,
                          timeout=httpx.Timeout(30.0, read=120.0), event_hooks={"request": [_https_only]},
                          headers={"User-Agent": f"AIContentFactory/{__version__} prepare-model",
                                   "Accept-Encoding": "identity"}) as client:

            def fill(name: str, want: dict[str, Any], dest: Path) -> None:
                url = f"{HUB}/{pin.repo}/resolve/{pin.revision}/{quote(name)}"
                try:
                    with client.stream("GET", url) as response:
                        if response.status_code != 200:
                            raise ModelDownloadFailed(f"model {role!r}: {name}: HTTP {response.status_code}")
                        length = response.headers.get("content-length")
                        if (length is not None and length.isdigit() and "content-encoding" not in response.headers
                                and int(length) != want["size_bytes"]):
                            raise ModelInvalid(f"model {role!r}: the Hub offers {name} with another size")
                        _write_verified(role, name, want, response.iter_bytes(CHUNK), dest)
                except httpx.HTTPError as exc:
                    raise ModelDownloadFailed(f"model {role!r}: {name} could not be fetched "
                                              f"({type(exc).__name__})") from None

            yield fill

    return _prepare(role, pin, models_dir, opened, "hub")
