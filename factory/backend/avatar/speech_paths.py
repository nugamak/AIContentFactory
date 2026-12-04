"""Local speech configuration must not contact a Windows share while opening Avatar Studio."""
import os
import re
import stat
from pathlib import Path


def _drive_type(root: str) -> int:
    import ctypes
    return ctypes.windll.kernel32.GetDriveTypeW(root)


def local_speech_file(path: Path) -> bool:
    if not path.is_absolute() or str(path).replace("\\", "/").startswith("//"):
        return False
    if os.name != "nt":
        return path.is_file()
    if (not re.fullmatch(r"[a-zA-Z]:", path.drive) or ".." in path.parts
            or _drive_type(path.anchor) not in {2, 3, 5, 6}):
        return False
    # Inspect each ancestor before touching its children. A local drive can contain a junction to a share.
    for member in (*reversed(path.parents), path):
        try:
            info = member.lstat()
        except OSError:
            return False
        if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return False
    return stat.S_ISREG(info.st_mode)
