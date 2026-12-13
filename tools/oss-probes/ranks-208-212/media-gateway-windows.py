import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import platform
import sys

import pydantic


def run(root):
    path=root/"base.py"
    spec=importlib.util.spec_from_file_location("base",path)
    upstream=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=upstream
    spec.loader.exec_module(upstream)
    request=upstream.VideoRequest(prompt="Fixture",duration=-1,aspect_ratio="bad",fps=0)
    response=upstream.VideoResponse(job_id="fixture",status="anything")
    assert request.duration==-1 and request.fps==0 and response.status=="anything"
    findings={"platform":platform.platform(),"pydantic":pydantic.__version__,
              "source_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
              "negative_duration":request.duration,"zero_fps":request.fps,
              "unknown_aspect_ratio":request.aspect_ratio,"unknown_status":response.status}
    (root/"gateway-result.json").write_text(json.dumps(findings,indent=2),encoding="utf-8")
    print(json.dumps(findings))


if __name__=="__main__":
    cli=argparse.ArgumentParser(description="Run offline Windows provider-contract shapes only.")
    cli.add_argument("folder",type=Path)
    run(cli.parse_args().folder.resolve())
