"""Qualify Pedalboard's built-in brickwall effect on generated float stereo."""
import json
from importlib.metadata import version
import platform
import time

import numpy as np
from pedalboard import BrickwallLimiter

rate=48000
audio=np.zeros((2,rate),dtype=np.float32)
audio[0,9000]=1.25
audio[1,9000]=.25
audio[:,20000:20300]=.025
limiter=BrickwallLimiter(ceiling_db=-1.0,lookahead_ms=5.0,true_peak=False)
start=time.perf_counter()
out=limiter(audio,rate)
elapsed=(time.perf_counter()-start)*1000
peak=float(np.max(np.abs(out)))
kept_channels=out.shape[0]
assert kept_channels==2 and peak<=float(10**(-1/20))+.00001
assert out.shape==audio.shape
print(json.dumps({
    "platform":platform.system(),"pedalboard":version("pedalboard"),"numpy":np.__version__,
    "sampleRateHz":rate,"shape":out.shape,"peakBefore":1.25,"peakAfter":peak,
    "transientBefore":9000,"transientAfter":int(np.argmax(np.abs(out[0]))),
    "quietPlateauBefore":.025,"quietPlateauAfter":float(out[0,20080]),
    "processingMs":round(elapsed,3),"pluginType":"built-in BrickwallLimiter","externalPluginLoaded":False,
},indent=2))
