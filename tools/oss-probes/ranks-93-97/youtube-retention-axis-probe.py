"""Run the pinned retention CLI on two owner-authored time interpretations."""
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

source = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as work:
    measure = Path(work) / "контроль удержания.csv"
    measure.write_text(
        "position,value\n0,100\n10,97\n20,95\n30,94\n40,72\n50,71\n60,69\n70,68\n",
        encoding="utf-8",
    )
    args = [sys.executable, "-I", "-B", str(source), str(measure), "--json"]
    output = subprocess.run(args, check=True, capture_output=True, timeout=5)
    no_metadata = json.loads(output.stdout)
    explicit_length = json.loads(subprocess.run(
        [*args, "--duration", "140"], check=True, capture_output=True, timeout=5,
    ).stdout)
assert no_metadata["cliffs"][0]["from"] == 30
assert no_metadata["cliffs"][0]["at_seconds"] is None
assert explicit_length["cliffs"][0]["at_seconds"] == 42
assert no_metadata["hook_leak"] != explicit_length["hook_leak"]
print(json.dumps({
    "platform": platform.system(), "python": platform.python_version(),
    "componentSha256": hashlib.sha256(source.read_bytes()).hexdigest(),
    "noMetadata": no_metadata, "explicit140SecondDuration": explicit_length,
    "actualAxisMeaning": "fixture can represent either seconds or percentages",
    "externalAnalyticsUsed": False,
}, indent=2))
