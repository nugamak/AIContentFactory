"""Run the pinned ShortGPT caption helpers without any backend imports."""
import hashlib
import json
from pathlib import Path
import platform
import runpy
import sys

source = Path(sys.argv[1])
module = runpy.run_path(source)
words = [
    {"text": "Привет", "start": .2, "end": .50},
    {"text": "Joe", "start": .65, "end": .95},
]
speech = {"segments": [{"start": .2, "end": .95, "text": "Привет Joe", "words": words}]}
captions = module["getCaptionsWithTime"](speech, maxCaptionSize=40)
blocks = module["getSpeechBlocks"](speech)
assert captions == [((.65, .95), "Привет Joe")]
assert blocks == [[[0, .95], "Привет Joe"]]
print(json.dumps({
    "platform": platform.system(), "python": platform.python_version(),
    "componentSha256": hashlib.sha256(source.read_bytes()).hexdigest(),
    "sourceWords": words, "captionOutput": captions, "speechBlocks": blocks,
    "wordAlignedExpectedStart": words[0]["start"],
    "rendererStarted": False,
}, ensure_ascii=True, indent=2))
