import argparse
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import platform
import subprocess
from typing import Any

import imageio_ffmpeg
import numpy as np


def write(root, name, filename, data):
    data.update(
        platform=platform.platform(), python=platform.python_version(),
        source_sha256=hashlib.sha256((root/filename).read_bytes()).hexdigest(),
    )
    (root/(name+"-result.json")).write_text(json.dumps(data,indent=2),encoding="utf-8")
    print(name,json.dumps(data))


def beat(root):
    filename="timeline-audio-filter.ts"
    f = subprocess.run(
        ["node","--input-type=module","-e",
         "import {buildTimelineAudioMixFilter as mix} from './timeline-audio-filter.ts';"
         "console.log(JSON.stringify({normal:mix(2,1),tiny:mix(2,.0004)}))"],
        cwd=root,encoding="utf-8",capture_output=True,check=True,timeout=10,
    )
    filters=json.loads(f.stdout)
    assert "duration=0.000" in filters["tiny"]
    executable=imageio_ffmpeg.get_ffmpeg_exe()

    def render(graph):
        args=[executable,"-nostdin","-v","error","-f","lavfi","-i",
              "aevalsrc=0.3*sin(2*PI*440*t)|0.1*sin(2*PI*440*t):s=48000:d=1",
              "-f","lavfi","-i","aevalsrc=if(gte(t\\,0.5)\\,0.8*sin(2*PI*440*t)\\,0)|"
              "if(gte(t\\,0.5)\\,0.96*sin(2*PI*440*t)\\,0):s=48000:d=1",
              "-filter_complex","[0:a][1:a]"+graph+"[out]",
              "-map","[out]","-t","1","-c:a","pcm_f32le","-f","f32le","pipe:1"]
        r=subprocess.run(args,capture_output=True,timeout=20,check=True)
        a=np.frombuffer(r.stdout,dtype="<f4").reshape(-1,2)
        assert tuple(a.shape)==(48000,2),a.shape
        def peak(x,y):
            return np.abs(a[int(x*48000):int(y*48000)]).max(axis=0).tolist()
        return {"early_peak":peak(.1,.4),"overlap_peak":peak(.65,.9)}
    base=render("amix=inputs=2:normalize=0,alimiter=latency=1")
    candidate=render(filters["normal"])
    assert np.allclose(base["early_peak"],[.3,.1],atol=1e-5),base
    assert np.allclose(candidate["early_peak"],base["early_peak"],atol=1e-5)
    assert np.allclose(base["overlap_peak"],[1,1.06/1.1],atol=1e-5),base
    assert np.allclose(candidate["overlap_peak"],[.95,.95*1.06/1.1],atol=1e-5),candidate
    write(root,"beat",filename,{
        "ffmpeg":imageio_ffmpeg.get_ffmpeg_version().split(" ")[0],
        "factory_filter_only":base,"beatdesign_filter_only":candidate,
        "duration_one_second_stereo_samples":48000,"tiny_duration_filter":filters["tiny"],
    })


def guide(root):
    filename="plan_adapter.py"
    tree=ast.parse((root/filename).read_text(encoding="utf-8"))
    function=next(x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=="_target_size")
    env={"Any":Any}
    exec(compile(ast.Module(body=[function],type_ignores=[]),str(root/filename),"exec"),env)
    target=env["_target_size"]
    converted=target(64.9,96)
    try:
        target(0,96)
    except ValueError:
        rejects_zero=True
    else:
        rejects_zero=False
    assert converted==(64,96) and rejects_zero
    write(root,"guide",filename,{"fractional_width":64.9,"output_size":converted,"zero_rejected":True})


def angelo(root):
    filename="versioning.py"
    spec=importlib.util.spec_from_file_location("versioning",root/filename)
    leaf=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(leaf)
    labels={x:leaf.release_of(x) for x in ("versioning_410.cc","versioning_401.cc","versioning_503.cc")}
    calls=[
        {"constant":"nodeA","side":"inputs","old":"Start","new":"In"},
        {"constant":"nodeA","side":"outputs","old":"In","new":"Out"},
        {"constant":"nodeA","side":"inputs","old":"In","new":"First frame"},
    ]
    output=leaf.resolve_chains(calls)
    assert labels=={"versioning_410.cc":(4,1),"versioning_401.cc":(4,1),"versioning_503.cc":(5,3)}
    assert output==[
        {"constant":"nodeA","side":"inputs","old":"Start","new":"First frame"},
        {"constant":"nodeA","side":"outputs","old":"In","new":"Out"},
    ],output
    write(root,"angelo",filename,{"parsed":labels,"collapsed_chain":output})


if __name__=="__main__":
    cli=argparse.ArgumentParser(description="Run offline Windows mix, geometry and version mapping probes.")
    cli.add_argument("folder",type=Path)
    folder=cli.parse_args().folder.resolve()
    beat(folder)
    guide(folder)
    angelo(folder)
