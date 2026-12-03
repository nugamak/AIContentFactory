"""Verify exported Beacon acceptance media against the actual segment and PCM artifacts."""
import argparse
from array import array
from hashlib import sha256
import json
import math
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory


def verify(root, ffmpeg):
    results = json.loads((root/"take-results.json").read_bytes())
    def decode(path, *args):
        return subprocess.check_output([ffmpeg,"-v","error","-nostdin","-i",path,*args,"-"])
    def frames(path):
        data = decode(path,"-an","-threads","1","-f","framemd5").decode()
        return [s.rsplit(",",1)[1].strip() for s in data.splitlines() if not s.startswith("#")]
    def sound(path):
        return array("h",decode(path,"-vn","-ac","1","-ar","16000","-f","s16le"))
    def corr(left,right):
        return sum(x*y for x,y in zip(left,right))/math.sqrt(sum(x*x for x in left)*sum(y*y for y in right))
    with TemporaryDirectory() as temp, sqlite3.connect((root/"data/db/factory.sqlite3").resolve().as_uri()+"?mode=ro",uri=True) as db:
        def artifact(digest,suffix):
            path = Path(temp)/(digest+suffix)
            if not path.exists():
                data, = db.execute("SELECT data FROM creative_references WHERE digest=?", (digest,)).fetchone()
                assert sha256(data).hexdigest()==digest
                path.write_bytes(data)
            return path
        summary = {}
        for label in ("original","saved-alternative","new-take","reordered"):
            record = results[label]
            output = root/(label+".mp4")
            source_frames = []
            seams=[]
            for frame,seg in zip(record["frames"],record["segments"],strict=True):
                artifact(frame["sha256"],".png")
                hashes = frames(artifact(seg["sha256"],".mp4"))
                assert len(hashes)==(frame["end_s"]-frame["start_s"])*24
                seams.append({"first":len(source_frames),"last":len(source_frames)+len(hashes)-1})
                source_frames.extend(hashes)
            assert source_frames == frames(output) and len(source_frames)==360
            dialogue_id,line = next(iter(record["dialogue"].items()))
            start = next(frame["start_s"] for frame in record["frames"] if frame["scene_id"]==dialogue_id)
            line_pcm = sound(artifact(line["sha256"],".wav"))
            bed_pcm = sound(artifact(record["global_voice"]["sha256"],".wav"))
            # Compare the audible regions separately. Both the shared and the selected local lines begin at their signed offsets.
            measurements={}
            for role,path in [("assembly",output),("review",root/(label+"-review.mp4"))]:
                if not path.exists():
                    continue
                pcm = sound(path)
                mix_corr = corr(bed_pcm,pcm[:len(bed_pcm)])
                line_corr = corr(line_pcm,pcm[start*16000:start*16000+len(line_pcm)])
                tail = max(map(abs,pcm[12*16000:14*16000]))
                assert mix_corr>.95 and line_corr>.95 and tail<40,(label,role,mix_corr,line_corr,tail)
                measurements[role]={"bed_correlation":round(mix_corr,5),"line_correlation":round(line_corr,5),"silent_tail_peak_s16":tail}
            # Count neutral white glyph pixels in the caption band. Beacon artwork uses colored inks.
            def white(at):
                data=decode(output,"-ss",str(at),"-vframes","1","-vf","crop=iw:ih/4:0:ih*0.68","-threads","1","-pix_fmt","rgb24","-f","rawvideo")
                return sum(min(pixel)>225 and max(pixel)-min(pixel)<12 for pixel in zip(*[iter(data)]*3))
            counts=[white(start+.12), white(start+len(line_pcm)/16000+.15)]
            assert counts[0] > counts[1]+50, (label,counts)
            summary[label]={"frames_matched":len(source_frames),"verified_ranges_frames_inclusive":seams,"dialogue_start_s":start,
                            "caption_glyph_pixels_during_after":counts,"audio_checks":measurements}
    return summary


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("acceptance_directory",type=Path)
    parser.add_argument("--ffmpeg",default="ffmpeg")
    args=parser.parse_args()
    print(json.dumps(verify(args.acceptance_directory,args.ffmpeg),indent=2))
