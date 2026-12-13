import argparse
import hashlib
import json
from pathlib import Path
import platform
import sys
import time

import torch


def run(root):
    sys.path.insert(0,str(root))
    from model.Model import ASD_Model
    torch.manual_seed(7)
    torch.set_num_threads(2)
    model=ASD_Model().eval()
    video=torch.full((1,8,112,112),120.0)
    audio=torch.arange(32*13,dtype=torch.float32).reshape(1,32,13)/416
    start=time.perf_counter()
    with torch.inference_mode():
        av,v=model(audio,video)
        time_ms=(time.perf_counter()-start)*1000
        av_short,_=model(audio[:,:4],video)
        try:
            model(audio[:,:16],video)
        except RuntimeError as err:
            mismatch=type(err).__name__
        else:
            mismatch="accepted"
    assert tuple(av.shape)==(8,128) and tuple(v.shape)==(8,128)
    assert tuple(av_short.shape)==(8,128) and mismatch=="RuntimeError"
    names=["Model.py","Encoder.py","Classifier.py"]
    data={"platform":platform.platform(),"torch":torch.__version__,"threads":torch.get_num_threads(),
          "audio_rows":32,"visual_frames":8,"output_shapes":[list(av.shape),list(v.shape)],
          "cold_forward_ms":time_ms,"four_row_audio_shape":list(av_short.shape),
          "sixteen_row_audio":mismatch,
          "sha256":{n:hashlib.sha256((root/"model"/n).read_bytes()).hexdigest() for n in names},
          "scope":"Randomly initialized CPU shape check only; no active-speaker accuracy measurement."}
    (root/"asd-result.json").write_text(json.dumps(data,indent=2),encoding="utf-8")
    print(json.dumps(data))


if __name__=="__main__":
    cli=argparse.ArgumentParser(description="Run pinned Light-ASD architecture on invented features.")
    cli.add_argument("folder",type=Path)
    run(cli.parse_args().folder.resolve())
