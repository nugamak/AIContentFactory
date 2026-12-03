"""Compare the native two-shot Blender export with the packaged picture and mix."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

import numpy as np


def measure(directory, ffmpeg):
    movie = directory/"blender-reordered.mp4"
    receipt = json.loads((directory/"native-result.json").read_bytes())
    assert sha256(movie.read_bytes()).hexdigest() == receipt["render_sha256"]
    graph = ("[1:v]split[a][b];[a]trim=start_frame=312,setpts=PTS-STARTPTS[intro];"
             "[b]trim=end_frame=312,setpts=PTS-STARTPTS[body];[intro][body]concat=n=2:v=1:a=0[reference];"
             "[0:v][reference]ssim=stats_file=ssim.txt")
    with TemporaryDirectory() as work:
        subprocess.run([ffmpeg,"-v","error","-nostdin","-i",movie,"-i",directory/"media/picture.mp4",
                        "-lavfi",graph,"-an","-f","null","-"],cwd=work,check=True)
        values = [float(v) for v in re.findall(r"All:([.0-9]+)",(Path(work)/"ssim.txt").read_text())]

    def samples(path):
        pcm = subprocess.check_output([ffmpeg,"-v","error","-nostdin","-i",path,"-map","0:a:0","-ar","16000",
                                       "-ac","1","-f","s16le","-"])
        return np.frombuffer(pcm,dtype="<i2").astype("float64")

    original, rendered = samples(directory/"media/mix.m4a"), samples(movie)
    n = 15*16000
    cross = np.fft.irfft(np.fft.rfft(rendered[:n],2*n)*np.conj(np.fft.rfft(original[:n],2*n)),2*n)
    lag = max(range(-16000,16001),key=lambda offset:cross[offset%(2*n)])
    zero_lag = float(np.corrcoef(original[:n],rendered[:n])[1,0])
    assert len(values)==360 and min(values)>.98 and lag==0 and zero_lag>.99
    return {"picture_frames":len(values),"minimum_ssim":min(values),"mean_ssim":round(float(np.mean(values)),6),
            "cut_adjacent_ssim":[values[47],values[48]],"audio_decode_rate":16000,
            "original_samples":len(original),"exported_samples":len(rendered),"audio_lag_samples":lag,
            "zero_lag_correlation":round(zero_lag,6)}


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_directory",type=Path)
    parser.add_argument("--ffmpeg",default="ffmpeg")
    args = parser.parse_args()
    print(json.dumps(measure(args.project_directory.resolve(),args.ffmpeg),indent=2))
