"""Check archived PyPI wheel filenames against this Windows interpreter."""
import argparse
import json
import platform
from pathlib import Path

from packaging.tags import sys_tags
from packaging.utils import parse_wheel_filename

releases = ("sglang/1.0.0", "sglang-kernel/0.4.11", "sgl-deep-gemm/0.2.9", "sgl-flash-mla/1.0.5")
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("receipt", type=Path)
reference = json.loads(parser.parse_args().receipt.read_text(encoding="utf-8-sig"))
records = reference["releases"]
assert set(records) == set(releases)
host = tuple(sys_tags())
receipt = {"platform": platform.system(), "python": platform.python_version(),
           "first_supported_tag": str(host[0]), "releases": {}}
assert platform.system() == "Windows"
for release in releases:
    filenames = records[release]["artifacts"]
    if not filenames or any(not name.endswith(".whl") for name in filenames):
        raise ValueError(f"{release} has missing wheel data or includes a source distribution")
    receipt["releases"][release] = {
        "metadata_url": records[release]["metadata_url"],
        "artifacts": filenames,
        "matching_wheels": [name for name in filenames if parse_wheel_filename(name)[3].intersection(host)],
    }
print(json.dumps(receipt, indent=2))
