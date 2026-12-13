"""Run the pinned upstream format and provenance linter on authored synthetic skills."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("upstream_linter", type=Path)
args = parser.parse_args()
digest = hashlib.sha256(args.upstream_linter.read_bytes()).hexdigest()
assert digest == "714d5bd2a32ac93e84fadd42b03a0d378eac4c07577a9800bc3e6919cdfb5cd1"

with tempfile.TemporaryDirectory() as work:
    root = Path(work)
    installed = root / "scripts" / "lint_skills.py"
    installed.parent.mkdir()
    shutil.copyfile(args.upstream_linter, installed)
    word_pair = "violet workbench"
    denylist = installed.parent / ".identifier-denylist.sha256"
    denylist.write_text(hashlib.sha256(word_pair.encode()).hexdigest() + "\n", encoding="utf-8")

    def skill(name, sources, body):
        folder = root / "skills" / name
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: Check a fixture for metadata and internal evidence.\n"
            f"{sources}---\n\n{body}\n", encoding="utf-8",
        )
        return folder

    good = skill("stage-notes", "sources: Factory-authored synthetic attachment\n", "Check coordinates.")
    bad = skill("no-evidence", "", "Check coordinates.")
    denied = skill("private-notes", "sources: Factory-authored synthetic attachment\n", word_pair)

    def lint(folder):
        run = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", str(installed), str(folder)], cwd=root, capture_output=True,
            text=True, encoding="utf-8", timeout=10,
        )
        combined = run.stdout + run.stderr
        assert word_pair not in combined
        return run.returncode, combined

    good_result = lint(good)
    bad_result = lint(bad)
    denied_result = lint(denied)
    assert good_result[0] == 0
    assert bad_result[0] == 1 and "missing `sources:`" in bad_result[1]
    assert denied_result[0] == 1 and "CLIENT-IDENTIFIER MATCH" in denied_result[1]
    denylist.write_text("invalid digest\n", encoding="utf-8")
    broken_result = lint(good)
    assert broken_result[0] == 2 and "malformed denylist entry" in broken_result[1]
print(json.dumps({
    "exact_sha256": digest,
    "valid_fixture": good_result[0],
    "missing_provenance": bad_result[0],
    "synthetic_identifier": denied_result[0],
    "malformed_denylist": broken_result[0],
    "identifier_in_diagnostics": False,
}, indent=2))
