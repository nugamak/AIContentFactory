# Beacon gesture qualification

Beacon is a second Factory-authored character with a fixed chassis, textured face, rear arm and front arm. Four authored poses put each glove across the body separately and both gloves at the same location. The renderer composites the rear arm, the opaque chassis, then the front arm. This fixture measures motion transfer and layer ordering. The narrated take has a static face.

With the [locked Three.js tool](../README.md) installed, generate landmarks from the repository root. Run the command once per duration with a fresh destination. Render a layered take using a separate Python environment with Pillow 11.3.0 and local FFmpeg. Supply a WAV with `--audio` to include narration.

```text
node tools/pose-motion/render.mjs --poses tools/pose-motion/fixtures/beacon-poses.json --rig tools/pose-motion/fixtures/beacon-rig.json --sequence rest,back,back,both,both,front,front,rest --seconds 5 --ffmpeg PATH_TO_FFMPEG --out motion-5
python tools/pose-motion/fixtures/render_beacon.py motion-5/motion/landmarks.json beacon-5s.mp4 --ffmpeg PATH_TO_FFMPEG
```

For the 15-second example use `--seconds 15` and a fresh destination. The measured narration consists of Denis takes RU 1, 2 and 4 from the [voice trial](../../voice-listening/README.md), in order, followed by 200 ms silence after each take. The combined WAV lasts 12.94 seconds. The MP4 has 15 seconds of AAC audio and 360 H.264 frames. Media and model weights remain local to the isolated trial.

Each render checks the authored joints against the retargeted landmarks, then decodes eight keyframes from the encoded video and checks the colors at both glove centers. An unoccluded face patch is compared against the uncompressed original. Both durations passed on Windows and Ubuntu, with a maximum keyframe joint difference of 0.864 px at 320×320. The encoded files differ across FFmpeg builds. The [receipts](../../../docs/oss/BEACON_GESTURE_RESULTS.json) record the shared landmarks and separate media hashes.

Set `FACTORY_BEACON_CLIP` to the five-second silent MP4, configure `FACTORY_FFMPEG_DIR` and run `python -m pytest -q tests/acceptance_beacon.py` against disposable storage. The Windows Creative Library trial uploaded the silent five-second take as an owned Action, bound it to three shots, then rendered a fifteen-second reference cut. All 24 inspected frames retained the expected glove ordering. Reopening Factory reproduced the same cut digest. Another account received HTTP 404 when reading the character, and the original account's export was refused after reference withdrawal.
