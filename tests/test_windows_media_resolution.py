"""NTFS canonicalization and account isolation, using temporary media directories."""
import ntpath
import os
from pathlib import Path

import pytest

from factory.backend.core.ids import new_ulid
from factory.backend.pipeline.storage import MediaPaths, UnsafePath

pytestmark = pytest.mark.skipif(os.name != "nt", reason="requires native Windows path resolution")


def test_parent_appearing_during_resolve_does_not_change_root_identity(tmp_path, monkeypatch):
    paths = MediaPaths(tmp_path)
    account = new_ulid()
    parent = tmp_path / account
    target = parent / "src"
    native_lookup = ntpath._getfinalpathname
    observed = []

    def create_parent_between_lookups(path):
        try:
            return native_lookup(path)
        except FileNotFoundError as error:
            if Path(path) == target and not observed:
                observed.append(error.winerror)
                parent.mkdir()
            raise

    monkeypatch.setattr(ntpath, "_getfinalpathname", create_parent_between_lookups)
    assert paths.resolve_rel(account, "src") == target
    assert observed == [3]  # The first native lookup saw a missing parent directory.
    target.mkdir()
    assert paths.resolve_rel(account, "src") == target.resolve(strict=True)


def test_existing_junctions_obey_media_and_account_boundaries(tmp_path):
    import _winapi

    paths = MediaPaths(tmp_path / "media")
    first, second = new_ulid(), new_ulid()
    first_dir = paths.root / first
    other_dir = paths.root / second
    first_dir.mkdir(parents=True)
    other_dir.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    for name, destination in (("outside", outside), ("other", other_dir)):
        junction = first_dir / name
        _winapi.CreateJunction(str(destination), str(junction))
        try:
            with pytest.raises(UnsafePath):
                paths.resolve_rel(first, name + "/new.mp4")
            assert not (destination / "new.mp4").exists()
        finally:
            junction.rmdir()
    alias = paths.root / new_ulid()
    _winapi.CreateJunction(str(other_dir), str(alias))
    try:
        with pytest.raises(UnsafePath):
            paths.resolve_rel(alias.name, "new.mp4")
    finally:
        alias.rmdir()
