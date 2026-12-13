"""Run a public MIT component on the existing Factory palette."""
import hashlib
import json
from pathlib import Path
import platform
import re
import runpy
import sys

upstream, css = (Path(arg) for arg in sys.argv[1:3])
component = runpy.run_path(upstream)
check = component["check"]
ratio = component["ratio"]
palette = dict(re.findall(r"^\s*--([\w-]+):\s*(#[0-9a-fA-F]{6});", css.read_text(encoding="utf-8"), flags=re.M))
rows = check(palette, [
    ["text", "bg"], ["text-3", "surface-2"], ["text-on-accent", "accent"],
    ["missing-control", "bg"],
])
assert all(row["aa"] for row in rows[:3])
assert rows[3]["error"] == "unknown token"
assert ratio("#767676", "#ffffff") >= 4.5
assert ratio("#777777", "#ffffff") < 4.5
print(json.dumps({
    "platform": platform.system(), "python": platform.python_version(),
    "componentSha256": hashlib.sha256(upstream.read_bytes()).hexdigest(),
    "paletteSha256": hashlib.sha256(css.read_bytes()).hexdigest(),
    "pairs": rows, "scope": "opaque token pairs, not DOM or screenshots",
}, indent=2))
