import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import platform
import sys
import time

import torch


def load(path):
    spec=importlib.util.spec_from_file_location(path.stem,path)
    module=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=module
    spec.loader.exec_module(module)
    return module


def save(root,name,files,findings):
    findings.update(platform=platform.platform(),python=platform.python_version())
    findings["sha256"]={name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in files}
    (root/(name+"-result.json")).write_text(json.dumps(findings,indent=2),encoding="utf-8")
    print(name,json.dumps(findings))


def henge(root):
    filename="workflow_export.py"
    exact=load(root/filename)
    images=["a/ref.png","b/ref.png"]
    graph={"1":{"class_type":"HengeLoadShot","inputs":{
        "pictures":json.dumps(images),"video":"take/ref.mp4","width":512,"height":320,"length":22,
    }},"2":{"class_type":"Collect","inputs":{"images":["1",0]}}}
    output,files,notes=exact.portable_graph(graph,"evidence_")
    assert output["1"]["class_type"]=="HengeLoadVideo"
    assert output["2"]["inputs"]["images"]==["1",0]
    assert graph["1"]["class_type"]=="HengeLoadShot"
    assert files=={"a/ref.png":"evidence_ref.png","b/ref.png":"evidence_1_ref.png",
                   "take/ref.mp4":"evidence_ref.mp4"}
    save(root,"henge",[filename,"legacy_loras.json"],{
        "exported_loaders":{k:x["class_type"] for k,x in output.items()},
        "source_names":files,"source_graph_unchanged":True,"consumer_link":["1",0],"notes":notes,
    })


def captions(root):
    filename="captions.py"
    exact=load(root/filename)
    words=[{"word":"first","start":1.95,"end":2.2},{"word":"кадр","start":2.4,"end":2.65}]
    rendered=exact.build_ass(words,2,2.5,{"uppercase":False})
    lines=[line.split(",",3)[1:3] for line in rendered.splitlines() if line.startswith("Dialogue:")]
    assert lines and lines[0][0]=="0:00:00.00"
    assert lines[-1][-1]=="0:00:00.65",lines
    boundary=exact._ts(59.999)
    assert boundary=="0:00:60.00"
    save(root,"captions",[filename],{
        "clip_length_seconds":.5,"ass_ranges":lines,"rendered_outro_overrun_seconds":.15,
        "minute_rollover_59_999":boundary,
    })


def asd(root):
    sys.path.insert(0,str(root))
    from model.Model import ASD_Model
    torch.manual_seed(7)
    torch.set_num_threads(2)
    model=ASD_Model().eval()
    video=torch.full((1,8,112,112),120.0)
    audio=torch.arange(32*13,dtype=torch.float32).reshape(1,32,13)/416
    start=time.perf_counter()
    outcomes=[]
    with torch.inference_mode():
        av,v=model(audio,video)
        time_ms=(time.perf_counter()-start)*1000
        for n in (4,16):
            try:
                model(audio[:,:n],video)
            except RuntimeError as err:
                outcomes.append(type(err).__name__)
            else:
                outcomes.append("accepted")
    assert tuple(av.shape)==(8,128) and tuple(v.shape)==(8,128)
    assert outcomes==["RuntimeError","RuntimeError"],outcomes
    save(root,"lr-asd",["model/"+p for p in ("Model.py","Encoder.py","Classifier.py")],{
        "torch":torch.__version__,"threads":torch.get_num_threads(),
        "audio_rows":32,"visual_frames":8,"output_shapes":[list(av.shape),list(v.shape)],
        "cold_forward_ms":time_ms,"four_row_audio":outcomes[0],"sixteen_row_audio":outcomes[1],
        "scope":"Randomly initialized CPU shape check only; no active-speaker accuracy measurement.",
    })


if __name__=="__main__":
    cli=argparse.ArgumentParser(description="Run offline Windows workflow, ASS and active-speaker shape probes.")
    cli.add_argument("folder",type=Path)
    folder=cli.parse_args().folder.resolve()
    henge(folder)
    captions(folder)
    asd(folder)
