"""First-run FFmpeg preparation, using local dummy binaries that are never executed."""
import sys

import pytest

from factory.cli import _copy_ffmpeg


def executable(tool):
    return tool + (".exe" if sys.platform == "win32" else "")


def test_incomplete_ffmpeg_pair_cannot_overwrite_existing_tool(tmp_path):
    source, target = tmp_path / "incoming", tmp_path / "installed"
    source.mkdir()
    target.mkdir()
    (source / executable("ffmpeg")).write_bytes(b"partial replacement")
    for tool in ("ffmpeg", "ffprobe"):
        (target / executable(tool)).write_bytes(b"existing " + tool.encode())
    with pytest.raises(SystemExit, match="ffprobe"):
        _copy_ffmpeg(source, target)
    for tool in ("ffmpeg", "ffprobe"):
        assert (target / executable(tool)).read_bytes() == b"existing " + tool.encode()


def test_already_installed_distribution_can_be_selected_again(tmp_path):
    source, target = tmp_path / "source", tmp_path / "installed"
    source.mkdir()
    files = {executable("ffmpeg"): b"video tool", executable("ffprobe"): b"probe", "runtime.dll": b"runtime"}
    for name, content in files.items():
        (source / name).write_bytes(content)
    _copy_ffmpeg(source, target)
    previous = {name: (target / name).stat().st_mtime_ns for name in files}
    _copy_ffmpeg(target, target)
    for name, content in files.items():
        assert (target / name).read_bytes() == content
        assert (target / name).stat().st_mtime_ns == previous[name]
