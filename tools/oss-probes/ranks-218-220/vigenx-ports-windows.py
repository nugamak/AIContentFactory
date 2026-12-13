import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import platform
import sys


def run(root):
    path=root/"ports.py"
    spec=importlib.util.spec_from_file_location(path.stem,path)
    module=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=module
    spec.loader.exec_module(module)
    paths={
        "typed_media_to_media":module.types_compatible(module.MEDIA,module.MEDIA),
        "cross_type_media_to_audio":module.types_compatible(module.MEDIA,module.AUDIO),
        "wildcard_to_audio":module.types_compatible(module.ANY,module.AUDIO),
        "unknown_to_same_unknown":module.types_compatible("not-a-port","not-a-port"),
    }
    assert paths=={"typed_media_to_media":True,"cross_type_media_to_audio":False,
                   "wildcard_to_audio":True,"unknown_to_same_unknown":True}
    captions=module.Subtitles([{"start":2.5,"end":2,"text":"Фраза"}]).normalized()
    assert captions==[(2.5,2,"Фраза")]
    result={"platform":platform.platform(),"python":platform.python_version(),
            "source_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
            "compatibility":paths,"normalized_reversed_caption":captions}
    (root/"vigenx-result.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps(result))


if __name__=="__main__":
    cli=argparse.ArgumentParser(description="Run pinned Vigenx port checks on authored values.")
    cli.add_argument("folder",type=Path)
    run(cli.parse_args().folder.resolve())
