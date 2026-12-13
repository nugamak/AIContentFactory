import hashlib
import json
from pathlib import Path
import platform
import runpy
import sys
import time

import pydantic

source = Path(sys.argv[1])
adapt = runpy.run_path(source)["json_schema_dict_to_pydantic"]
schema = {
    "type": "object",
    "additionalProperties": False,
    "required": ["version", "seconds", "line"],
    "properties": {
        "version": {"type": "integer", "const": 2},
        "seconds": {"type": "integer", "minimum": 1, "maximum": 10},
        "line": {"type": ["string", "null"]},
    },
}
started = time.perf_counter()
result_type = adapt(schema, "DailyFixture")
build_ms = (time.perf_counter() - started) * 1000
assert result_type.model_validate({"version": 2, "seconds": 1, "line": None}).line is None
errors = {}
for key, data in {
    "wrong_version": {"version": 1, "seconds": 1, "line": None},
    "omitted_line": {"version": 2, "seconds": 1},
}.items():
    try:
        result_type.model_validate(data)
    except pydantic.ValidationError as exc:
        errors[key] = exc.errors()[0]["type"]
    else:
        raise AssertionError(f"{key} was accepted")
out_of_bounds = result_type.model_validate({"version": 2, "seconds": 0, "line": "Тест"}).model_dump()
extra_ignored = result_type.model_validate({"version": 2, "seconds": 1, "line": "Test", "other": 1}).model_dump()
coerced = result_type.model_validate({"version": 2, "seconds": "1", "line": None}).seconds
assert (out_of_bounds["seconds"], coerced, "other" in extra_ignored) == (0, 1, False)
print(json.dumps({
    "platform": platform.system(), "python": platform.python_version(),
    "pydantic": pydantic.__version__, "sourceSha256": hashlib.sha256(source.read_bytes()).hexdigest(),
    "invalidRejected": errors, "zeroAccepted": out_of_bounds["seconds"], "stringCoercedToInteger": coerced,
    "unlistedKeyIgnored": "other" not in extra_ignored, "buildMs": round(build_ms, 3),
    "providerStarted": False,
}, indent=2))
