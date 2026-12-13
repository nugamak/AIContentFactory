import argparse
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import platform
import sys
import tempfile
import xml.etree.ElementTree as ET


def run(root):
    sys.path.insert(0,str(root))
    from services.integrations._shared.shorts_timeline import write_fcpxml,write_srt,write_xmeml
    from services.integrations._shared.timeline_ir import CaptionCue,MediaClip,Piece,ShortSequence
    with tempfile.TemporaryDirectory(prefix="factory-podcli-") as work:
        folder=Path(work)
        path=folder/"Source камера.mp4"
        rate=30000/1001
        media=MediaClip(path,rate,120,1280,720,True,2)
        sequence=ShortSequence("Клип",1080,1920,rate,
            [Piece(media,Fraction(0),15),Piece(media,Fraction(1001,1000),15)],
            [CaptionCue(0,6,"First"),CaptionCue(15,35,"Финал"),CaptionCue(31,35,"omitted")])
        fcpx=ET.parse(write_fcpxml([sequence],folder/"trial.fcpxml",project_name="Factory probe"))
        edl=ET.parse(write_xmeml([sequence],folder/"trial.xml",project_name="Factory probe"))
        srt=write_srt(sequence,folder/"trial.srt").read_text(encoding="utf-8")
        duration=fcpx.find(".//sequence").attrib["duration"]
        intervals=[line for line in srt.splitlines() if "-->" in line]
        assert duration=="1001/1000s",duration
        assert intervals==["00:00:00,000 --> 00:00:00,200","00:00:00,500 --> 00:00:01,001"],intervals
        tracks=edl.findall(".//sequence/media/audio/track")
        assert len(tracks)==2 and "omitted" not in srt
        uris=[item.text for item in edl.findall(".//pathurl") if item.text]
        assert uris and all(uri.startswith("file:") for uri in uris),uris
    files=list(sorted(p for p in (root/"services").rglob("*.py")))
    data={"platform":platform.platform(),"python":platform.python_version(),
          "sha256":{p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
          "rate_fraction":"30000/1001","fcpxml_duration":duration,"caption_intervals":intervals,
          "xml_audio_tracks":len(tracks),"xmeml_file_url_references":len(uris),
          "contain_absolute_file_urls":True,"structural_fixture_only":True}
    (root/"podcli-result.json").write_text(json.dumps(data,indent=2),encoding="utf-8")
    print(json.dumps(data))


if __name__=="__main__":
    cli=argparse.ArgumentParser(description="Run pinned structural timeline writers on authored metadata.")
    cli.add_argument("folder",type=Path)
    run(cli.parse_args().folder.resolve())
