"""Exercise the pinned Podcastfy transcript format validator without TTS."""
import ast
import hashlib
import json
import logging
from pathlib import Path
import platform
import re
import sys

source = Path(sys.argv[1]).read_bytes()
node = next(x for x in ast.walk(ast.parse(source)) if isinstance(x, ast.FunctionDef) and x.name == "_validate_transcript_format")
space = {"re": re, "logger": logging.getLogger("offline-podcastfy")}
space["logger"].disabled = True
exec(compile(ast.Module(body=[node],type_ignores=[]), "<pinned-Podcastfy>", "exec"), space)
validate = space["_validate_transcript_format"]
cases = {
    "valid_ru_en": "<Person1>Кадр готов.</Person1><Person2>Export the master.</Person2>",
    "untagged_text": "Кадр готов. Export the master.",
    "crossed_nested_tags": "<Person1>x<Person2>y</Person1><Person2>z</Person2></Person2>",
    "open_only": "<Person1>Something",
}
out = {}
for key,value in cases.items():
    try:
        validate(None,value)
    except ValueError as exc:
        out[key] = str(exc)
    else:
        out[key] = "accepted"
assert list(out.values())[:3] == ["accepted", "accepted", "accepted"]
assert "Mismatched Person1" in out["open_only"]
print(json.dumps({
    "platform":platform.system(),"python":platform.python_version(),"sourceSha256":hashlib.sha256(source).hexdigest(),
    "results":out,"providersStarted":False,
},indent=2))
