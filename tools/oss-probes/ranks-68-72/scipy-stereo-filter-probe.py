"""Validate zero-phase offline stereo filtering while keeping sample clocks."""
import json
import platform
import time

import numpy as np
import scipy
from scipy.signal import butter, sosfilt, sosfiltfilt

sample_rate = 48_000
n = 48_000
event_at = 17_000
t = np.arange(n) / sample_rate
left = .02 * np.sin(2 * np.pi * 35 * t)
left[event_at] += 1
right = .75 * np.sin(2 * np.pi * 1200 * t)
samples = np.stack((left, right))
sos = butter(4, [350, 2400], btype="bandpass", fs=sample_rate, output="sos")
start = time.perf_counter()
offline = sosfiltfilt(sos, samples, axis=1)
elapsed = (time.perf_counter() - start) * 1000
causal = sosfilt(sos, samples, axis=1)
offline_idx, causal_idx = int(np.argmax(offline[0])), int(np.argmax(causal[0]))
assert offline.shape == causal.shape == (2, n)
assert offline_idx == event_at and causal_idx > event_at
background_ratio = np.std(offline[0, 1000:10_000]) / np.std(samples[0, 1000:10_000])
music_ratio = np.std(offline[1, 1000:-1000]) / np.std(samples[1, 1000:-1000])
assert background_ratio < .01 and music_ratio > .98
try:
    sosfiltfilt(sos, samples[:, :4], axis=1)
except ValueError as exc:
    short_input_error = str(exc)
else:
    raise AssertionError("short block unexpectedly passed")
print(json.dumps({
    "platform": platform.system(), "scipy": scipy.__version__, "numpy": np.__version__,
    "sampleRateHz": sample_rate, "shape": offline.shape, "inputTransient": event_at,
    "ordinaryForwardFilterTransient": causal_idx, "zeroPhaseTransient": offline_idx,
    "rumbleRmsRatio": float(background_ratio), "passbandRmsRatio": float(music_ratio),
    "shortInputError": short_input_error, "elapsedMs": round(elapsed, 3),
}, indent=2))
