import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import platform
import sys


def load(path):
    spec=importlib.util.spec_from_file_location(path.stem,path)
    module=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=module
    spec.loader.exec_module(module)
    return module


def save(root,name,filename,data):
    data.update(platform=platform.platform(),python=platform.python_version(),
                source_sha256=hashlib.sha256((root/filename).read_bytes()).hexdigest())
    (root/(name+"-result.json")).write_text(json.dumps(data,indent=2),encoding="utf-8")
    print(name,json.dumps(data))


def run(root):
    ass=load(root/"assformat.py")
    output=[ass.timestamp(x) for x in (-.5,59.999,3599.999)]
    assert output==["0:00:00.00","0:01:00.00","1:00:00.00"]
    literal=ass.escape_text("Фраза {кадр} \\ текст")
    assert literal=="Фраза (кадр)  текст"
    save(root,"lemontage","assformat.py",{"inputs_seconds":[-.5,59.999,3599.999],
        "timestamps":output,"escaped_literal":literal})
    batch=load(root/"batch_loader_utils.py")
    values=batch.normalize_memory_batch_values([" shot-B ","shot-A"],label="Fixtures")
    flags=batch.normalize_memory_batch_flags("1",count=2,label="Flags")
    invalid=[]
    for args in (("1,0,1",2),("yes,mismatch",2)):
        try:
            batch.normalize_memory_batch_flags(args[0],count=args[1],label="Flags")
        except ValueError as error:
            invalid.append(str(error))
    assert values==["shot-B","shot-A"] and flags==[True,False] and len(invalid)==2
    save(root,"vlo","batch_loader_utils.py",{"normalized_order":values,"short_flags":flags,
        "rejected":invalid})
    score=load(root/"scorer.py").SegmentScorer()
    ranges=[{"name":"best","start_time":0,"end_time":20},
            {"name":"same-threshold","start_time":14,"end_time":34},
            {"name":"nested","start_time":5,"end_time":12}]
    output=score.filter_overlapping(ranges)
    selected=[r["name"] for r in output]
    assert selected==["best","same-threshold"]
    save(root,"arena","scorer.py",{"selected":selected,"overlap_fraction_at_threshold":.3,
         "nested_short_fraction":1,"requires_ranked_input":True})


if __name__=="__main__":
    cli=argparse.ArgumentParser(description="Run offline Windows caption, batch and selection probes.")
    cli.add_argument("folder",type=Path)
    run(cli.parse_args().folder.resolve())
