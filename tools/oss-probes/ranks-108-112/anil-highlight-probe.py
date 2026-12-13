"""Only the pinned local highlight sanitation and dedupe functions."""
import ast
import hashlib
import json
import math
from pathlib import Path
import platform
import re
import sys
from typing import Dict, List

source=Path(sys.argv[1]).read_bytes()
names={"_parse_json_loose","_coerce_float","_coerce_int","_sanitize_highlights","dedupe_highlights"}
nodes=[x for x in ast.parse(source).body if isinstance(x,ast.FunctionDef) and x.name in names]
assert {node.name for node in nodes} == names
scope={"Dict":Dict,"List":List,"json":json,"re":re}
exec(compile(ast.Module(body=nodes,type_ignores=[]),"<pinned-highlights>","exec"),scope)
clean=scope["_sanitize_highlights"]
sample=scope["_parse_json_loose"]('```json\n{"highlights":[{"start_time":2,"end_time":80,"score":999}]}\n```')
fixed=clean(sample["highlights"],15)
assert fixed[0]["end_time"]==15 and fixed[0]["score"]==100
nan=clean([{"start_time":"NaN","end_time":9,"score":20}],15)
assert math.isnan(nan[0]["start_time"])
try:
    clean([{"start_time":2,"end_time":4,"score":"Infinity"}],15)
except OverflowError as err:
    infinity_error=type(err).__name__
else:
    raise AssertionError("Infinite numeric score unexpectedly passed")
candidates=clean([
    {"start_time":2,"end_time":12,"score":90,"title":"selected"},
    {"start_time":3,"end_time":8,"score":80,"title":"short contained"},
    {"start_time":0,"end_time":30,"score":70,"title":"long container"},
],40)
kept=[item["title"] for item in scope["dedupe_highlights"](candidates)]
assert kept==["selected","long container"]
print(json.dumps({
    "platform":platform.system(),"python":platform.python_version(),"sourceSha256":hashlib.sha256(source).hexdigest(),
    "durationAndScoreClamped":fixed[0],"nanStartAccepted":True,"infiniteScoreError":infinity_error,
    "keptAfterDedup":kept,"llmStarted":False,
},indent=2))
