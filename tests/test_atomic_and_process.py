from __future__ import annotations

import hashlib
import subprocess
import sys

import pytest

from factory.backend.core.atomic import atomic_writer, finalize_atomic, tmp_path_for, write_atomic
from factory.backend.core.process import current_identity, identify, is_alive


def test_write_atomic_returns_sha256_and_leaves_no_tmp(tmp_path):
    target = tmp_path / "out" / "a.bin"
    digest = write_atomic(target, b"hello")
    assert target.read_bytes() == b"hello"
    assert digest == hashlib.sha256(b"hello").hexdigest()
    assert not tmp_path_for(target).exists()


def test_failed_write_keeps_the_old_file(tmp_path):
    target = tmp_path / "a.txt"
    target.write_bytes(b"old")
    with pytest.raises(RuntimeError):
        with atomic_writer(target) as fh:
            fh.write(b"half")
            raise RuntimeError("crash in the middle")
    assert target.read_bytes() == b"old"
    assert not tmp_path_for(target).exists()


def test_failed_validation_deletes_tmp_and_keeps_the_old_file(tmp_path):
    target = tmp_path / "a.txt"
    target.write_bytes(b"old")
    tmp = tmp_path_for(target)
    tmp.write_bytes(b"broken")

    def validate(path):
        raise ValueError("not a valid media file")

    with pytest.raises(ValueError):
        finalize_atomic(tmp, target, validate=validate)
    assert target.read_bytes() == b"old"
    assert not tmp.exists()


def test_current_process_is_alive_and_create_time_must_match():
    me = current_identity()
    assert is_alive(me.pid, me.create_time)
    assert not is_alive(me.pid, me.create_time + 5)   # same PID, different process (PID reuse)
    assert not is_alive(None, None)


def test_dead_process_is_not_alive():
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    identity = identify(proc.pid)
    proc.wait()
    assert identity is None or not is_alive(identity.pid, identity.create_time)
