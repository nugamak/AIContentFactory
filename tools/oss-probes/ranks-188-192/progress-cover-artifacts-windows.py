import argparse
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import platform
import re
import sys
import tempfile

from PIL import Image, ImageDraw


def load(path):
    spec=importlib.util.spec_from_file_location(path.stem,path)
    module=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=module
    spec.loader.exec_module(module)
    return module


def save(root,name,path,data):
    data.update(
        platform=platform.platform(), python=platform.python_version(),
        source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )
    (root/(name+"-result.json")).write_text(json.dumps(data,indent=2),encoding="utf-8")
    print(name,json.dumps(data))


def progress(root):
    path=root/"kandinsky_progress.py"
    exact=load(path)
    buf=io.StringIO()
    with exact.denoising_progress(3,file=buf) as bar:
        for _ in range(3):
            bar.update()
    lines=buf.getvalue().splitlines()
    labels=re.findall(r"\d+/3",buf.getvalue())
    assert labels==["0/3","1/3","2/3","3/3"] and "\r" not in buf.getvalue(),lines
    assert max(map(len,lines))<=80
    save(root,"progress",path,{"steps":labels,"carriage_returns":0,"max_columns":max(map(len,lines))})


def safe_area(root):
    path=root/"cover_safe_area.py"
    exact=load(path)
    w,h=540,960
    top,bottom=exact.band_for(h,240,1680)
    inside=exact.check_boxes(w,h,[{"id":"caption","x0":60,"y0":120,"x1":480,"y1":840}],top,bottom,60)
    outside=exact.check_boxes(w,h,[{"id":"caption","x0":59,"y0":119,"x1":480,"y1":840}],top,bottom,60)
    fixture=Image.new("RGB",(w,h),"black")
    brush=ImageDraw.Draw(fixture)
    for x in range(100,300,8):
        brush.rectangle((x,30,x+3,95),fill="white")
    detail,ranges=exact.detect_rows(fixture,top,bottom)
    assert (top,bottom)==(120,840)
    assert inside==[] and len(outside)==2 and len(detail)==1
    save(root,"safe_area",path,{
        "authored_dimensions":[w,h],"safe_vertical_band":[top,bottom],
        "declared_inside_issues":len(inside),"declared_outside_issues":outside,
        "stripe_fixture_contains_text":False,"flagged_rows":ranges,
    })


def artifacts(root):
    path=root/"artifacts.py"
    exact=load(path)
    payload=bytes(range(16))
    with tempfile.TemporaryDirectory(prefix="factory-vlo-artifacts-") as temp:
        base=Path(temp).resolve()
        fixture=(base/"artifacts").resolve()
        assert fixture.parent==base and not fixture.exists()
        store=exact.JobArtifactStore(fixture)
        asset=store.create_input("owner1",payload,filename="owned.dat",content_type="application/octet-stream")
        store.claim_inputs("owner1","job1",(asset.artifact_id,))
        assert store.read_for_job("owner1","job1",asset.artifact_id)==payload
        assert asset.sha256==hashlib.sha256(payload).hexdigest()
        try:
            store.read_for_job("owner2","job1",asset.artifact_id)
        except exact.JobArtifactNotFoundError:
            other=True
        else:
            other=False
        assert other
        old_files=sum(f.is_file() for f in fixture.rglob("*"))
        assert fixture.parent==base and old_files==1
        reopened=exact.JobArtifactStore(fixture)
        files_after_reopen=sum(f.is_file() for f in fixture.rglob("*"))
        try:
            reopened.read_for_job("owner1","job1",asset.artifact_id)
        except exact.JobArtifactNotFoundError:
            own_gone=True
        else:
            own_gone=False
        assert own_gone and files_after_reopen==0
    save(root,"vlo",path,{
        "other_owner_denied":other, "persisted_files_before_reopen":old_files,
        "persisted_files_after_reopen":files_after_reopen,"old_artifact_missing_after_reopen":own_gone,
        "payload_sha256":asset.sha256,
    })


if __name__=="__main__":
    cli=argparse.ArgumentParser(description="Run offline Windows progress, cover and artifact fixtures.")
    cli.add_argument("folder",type=Path)
    folder=cli.parse_args().folder.resolve()
    progress(folder)
    safe_area(folder)
    artifacts(folder)
