"""Validate only the pinned worker-return JSON schema against authored design fixtures."""
import json
from pathlib import Path
import sys
import hashlib

from jsonschema import Draft202012Validator
from referencing import Registry

path = Path(sys.argv[1])
raw = path.read_bytes()
digest = hashlib.sha256(raw).hexdigest()
assert digest == "f5fcc188feeb22a44ab6642f1102ac829f08bf41e779c854c28be55bb8748ccb"
schema = json.loads(raw)
Draft202012Validator.check_schema(schema)
validator = Draft202012Validator(schema, registry=Registry())
good = {"subtree_index": [{"path": "frontend/src/creative", "summary": "Existing stage marker behavior."}]}
assert validator.is_valid(good)
assert not validator.is_valid({"subtree_index": [{"path": "frontend/src/creative"}]})
assert not validator.is_valid({**good, "incomplete": [{"path": "docs", "ranges": [1], "reason": "Fixture"}]})
assert validator.is_valid({**good, "untested_extra": True})
print(json.dumps({
    "schema_sha256": digest,
    "valid_fixture": True, "missing_summary_rejected": True,
    "nonstring_range_rejected": True, "unknown_root_field_accepted": True, "agent_run": False,
}, indent=2))
