"""Qualify librosa.effects.split using authored stereo signals."""
import json
import platform
import time

import librosa
import numpy as np

sample_rate = 16_000
frames = 64_000
t = np.arange(frames, dtype=np.float64) / sample_rate
stereo = np.zeros((2, frames), dtype=np.float32)
stereo[0, 8_000:16_000] = .2 * np.sin(2 * np.pi * 500 * t[8_000:16_000])
stereo[1, 38_400:46_400] = .020 * np.sin(2 * np.pi * 610 * t[38_400:46_400])
controls = dict(top_db=30, frame_length=512, hop_length=128)
started = time.perf_counter()
default = librosa.effects.split(stereo, **controls).tolist()
wall_ms = (time.perf_counter() - started) * 1000
left = librosa.effects.split(stereo[0], **controls).tolist()
fixed = librosa.effects.split(stereo, **controls, ref=1.0).tolist()
silent = np.zeros_like(stereo)
silent_relative = librosa.effects.split(silent, **controls).tolist()
silent_fixed = librosa.effects.split(silent, **controls, ref=1.0).tolist()
assert len(left) == len(fixed) == 1
assert len(default) == 2 and default[1][0] <= 38400 < default[1][1]
assert silent_relative == [[0, frames]]
assert silent_fixed == []
print(json.dumps({
    "platform": platform.system(), "librosa": librosa.__version__,
    "numpy": np.__version__, "sampleRateHz": sample_rate, "inputSamples": frames,
    "stereoRelative": default, "leftOnly": left, "stereoAbsoluteFullScale": fixed,
    "silenceRelative": silent_relative, "silenceAbsoluteFullScale": silent_fixed,
    "firstCallMs": round(wall_ms, 3),
}, indent=2))
