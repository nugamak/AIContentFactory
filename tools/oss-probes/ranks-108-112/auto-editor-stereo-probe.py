"""Run the checksum-pinned Windows auto-editor on authored stereo."""
import array
import hashlib
import json
import math
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time
import wave

bin_path=Path(sys.argv[1]).resolve()
sha=hashlib.sha256(bin_path.read_bytes()).hexdigest()
assert sha=="f4f63ff26b92b4d725195d333478dfdc3d76ea82eec8ec888ff3902cef9bb174"
rate=48_000
left=(.8,1.4)
right=(2.4,3.2)
frames=array.array("h")
for index in range(4*rate):
    t=index/rate
    frames.append(int(11000*math.sin(2*math.pi*550*t)) if left[0]<=t<left[1] else 0)
    frames.append(int(5200*math.sin(2*math.pi*700*t)) if right[0]<=t<right[1] else 0)
with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp:
    root=Path(temp)
    source=root/"стерео дар.wav"
    with wave.open(str(source),"wb") as stream:
        stream.setparams((2,2,rate,0,"NONE","not compressed"))
        stream.writeframes(frames.tobytes())
    receipts={}
    for channel in ("all","left","right"):
        out=root/f"{channel}.v3"
        argv=[str(bin_path),str(source),"--no-cache","--frame-rate","25","--margin","0",
              "--edit",f"audio:threshold=6%,channel={channel}","--export","v3","-o",str(out)]
        started=time.perf_counter()
        run=subprocess.run(argv,cwd=root,capture_output=True,timeout=20)
        if run.returncode:
            raise RuntimeError(run.stdout.decode(errors="replace") + run.stderr.decode(errors="replace"))
        timeline=json.loads(out.read_text(encoding="utf-8-sig"))
        duration_ms=(time.perf_counter()-started)*1000
        # The source name has Cyrillic, but reproduction evidence excludes temporary absolute paths.
        audio_layer=timeline["a"][0]
        spans=[{key: clip[key] for key in ("start","dur","offset","stream")} for clip in audio_layer]
        expected_spans={"all":[(0,15,20),(15,20,60)],"left":[(0,15,20)],"right":[(0,20,60)]}
        assert [(clip["start"],clip["dur"],clip["offset"]) for clip in spans]==expected_spans[channel]
        receipts[channel]={"timebase":timeline["timebase"],"layout":timeline["layout"],"spans":spans,
                           "sourcePathsAbsolute":all(Path(clip["src"]).is_absolute() for clip in audio_layer),
                           "durationMs":round(duration_ms,3)}
    print(json.dumps({
        "platform":platform.system(),"sourceRate":rate,"binarySha256":sha,
        "duration":4.0,"knownSourceSeconds":{"left":left,"right":right},
        "trials":receipts,
    },indent=2))
