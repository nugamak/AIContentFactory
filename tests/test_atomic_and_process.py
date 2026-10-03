from __future__ import annotations

import hashlib
import subprocess
import sys

import pytest

from factory.backend.core.atomic import atomic_writer, finalize_atomic, tmp_path_for, write_atomic
from factory.backend.core.process import current_identity, identify, is_alive
from tests.helpers import wait_until_dead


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
    if identity is not None:
        wait_until_dead(identity.pid, identity.create_time, what="exited process seen as dead")


def test_killed_process_is_dead_while_its_handle_is_still_held():
    """Windows keeps an exited process visible while a handle is open (here: the Popen object)."""
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    identity = identify(proc.pid)
    assert identity is not None and is_alive(identity.pid, identity.create_time)
    proc.kill()
    proc.wait()
    wait_until_dead(identity.pid, identity.create_time, what="killed process seen as dead")
    assert proc.returncode is not None   # the Popen object (and its handle) is still alive here
