# Beacon gesture qualification

For a human-shaped 3D character with a fixed camera, the [MakeHuman speech procedure](../../../docs/oss/MAKEHUMAN_SPEECH_TRIAL.md) exports an animated glTF and renders the matching recording for Daily.

For an independently moving head in the approved portrait framing, render a tilt from the layered character and the saved front crop:

```text
python tools/pose-motion/fixtures/render_beacon_tilt.py PORTRAIT_DIRECTORY NEW_TAKE --frames 121 --degrees -18 --ffmpeg PATH_TO_FFMPEG
```

The torso stays fixed. The head and antenna rotate around the neck, hold the requested angle and return. Both unencoded endpoints must match the original portrait pixels. The silent video and receipt appear together in the output directory. Windows and Ubuntu produced identical decoded frames with Pillow 11.3.0 and OpenCV 5.0.0. See the [decoded angles and comparison with Wan](../../../docs/oss/VACE_MOTION_RESULTS.json).

Use the native timing packet from the [Piper generator](../../voice-listening/README.md#export-phoneme-timing-with-the-audio) to make the character speak while turning its head:

```text
python tools/pose-motion/fixtures/render_beacon_tilt.py PORTRAIT_DIRECTORY NEW_TAKE --frames 360 --audio joined.wav --piper-alignment joined.alignment.json --ffmpeg PATH_TO_FFMPEG
```

Speech takes run at 24 fps. Choose 120 frames for five seconds or 360 for fifteen. The tool verifies the WAV and timing record and places the matching mouth shape on the head before rotation. It decodes the result, reverses the crop and neck rotation, and checks every mouth against the seven rig drawings. Bind the resulting silent clip as an Action reference in Creative Library and select the same separately granted WAV as narration. The finished Russian masters retained all 360 expected mouth shapes and aligned with the source audio at sample zero on both systems.

Beacon is a second Factory-authored character with a fixed chassis, textured face and two articulated arms. Four authored poses put each glove across the body separately and both gloves at the same location. The original fixture uses fixed layers. The optional depth track and Mark model add authored layer changes and speech-driven jaw opening.

With the [locked Three.js tool](../README.md) installed, generate landmarks from the repository root. Run the command once per duration with a fresh destination. Render a layered take using a separate Python environment with Pillow 11.3.0 and local FFmpeg. Supply a WAV with `--audio` to include narration.

```text
node tools/pose-motion/render.mjs --poses tools/pose-motion/fixtures/beacon-poses.json --rig tools/pose-motion/fixtures/beacon-rig.json --sequence rest,back,back,both,both,front,front,rest --seconds 5 --ffmpeg PATH_TO_FFMPEG --out motion-5
python tools/pose-motion/fixtures/render_beacon.py motion-5/motion/landmarks.json beacon-5s.mp4 --ffmpeg PATH_TO_FFMPEG
```

For the 15-second example use `--seconds 15` and a fresh destination. The measured narration consists of Denis takes RU 1, 2 and 4 from the [voice trial](../../voice-listening/README.md), in order, followed by 200 ms silence after each take. The combined WAV lasts 12.94 seconds. The MP4 has 15 seconds of AAC audio and 360 H.264 frames. Media and model weights remain local to the isolated trial.

Each render checks the authored joints against the retargeted landmarks, then decodes eight keyframes from the encoded video and checks the colors at both glove centers. An unoccluded face patch is compared against the uncompressed original. Both durations passed on Windows and Ubuntu, with a maximum keyframe joint difference of 0.864 px at 320×320. The encoded files differ across FFmpeg builds. The [receipts](../../../docs/oss/BEACON_GESTURE_RESULTS.json) record the shared landmarks and separate media hashes.

Set `FACTORY_BEACON_CLIP` to the five-second silent MP4, configure `FACTORY_FFMPEG_DIR` and run `python -m pytest -q tests/acceptance_beacon.py` against disposable storage. The Windows Creative Library trial uploaded the silent five-second take as an owned Action, bound it to three shots, then rendered a fifteen-second reference cut. All 24 inspected frames retained the expected glove ordering. Reopening Factory reproduced the same cut digest. Another account received HTTP 404 when reading the character, and the original account's export was refused after reference withdrawal.

## Render a speaking gesture

Use the licensed local [Avatar Studio Mark runtime](../../../docs/AVATAR_STUDIO.md) for the second command. It needs the five pinned local model files, a CUDA-capable ONNX Runtime and the dependencies used by Avatar Studio, including SciPy, plus Pillow. The normalized input PCM drives both Mark and the encoded audio track. The fixture samples the existing 30 fps jaw coefficient at each 24 fps output timestamp. It checks the mouth opening against decoded pixels on every frame.

```text
node tools/pose-motion/render.mjs --poses tools/pose-motion/fixtures/beacon-poses.json --rig tools/pose-motion/fixtures/beacon-rig.json --sequence rest,back,back,both,both,front,front,rest --layers tools/pose-motion/fixtures/beacon-depth.json --seconds 15 --ffmpeg PATH_TO_FFMPEG --out motion-depth-15
python tools/pose-motion/fixtures/render_beacon.py motion-depth-15/motion/landmarks.json beacon-speaking.mp4 --ffmpeg PATH_TO_FFMPEG --audio narration.wav --mark-model LOCAL_MARK_DIRECTORY
```

In the Creative Library trial, a single 15-second shot used this clip and a separately granted WAV. For a repeat of all cases set `FACTORY_BEACON_DEPTH_CLIP` to the silent layered five-second take, `FACTORY_BEACON_MARK_CLIP` to the Russian speaking take, and `FACTORY_BEACON_NARRATION` to its original licensed trial WAV, in addition to the base fixture above. GPU inference was measured on Windows. The same generated take was edited, decoded and replayed separately on Windows and Ubuntu. [Measurements and output hashes](../../../docs/oss/BEACON_DEPTH_RESULTS.json)

### Run the speaking gesture on a CPU

Append `--mark-device cpu` to the Python command above and choose a fresh output filename. Install the CPU build of ONNX Runtime in the standalone Python environment and use the same five verified Mark files. The receipt records the provider that ran the profiled heavy operators. Omitting the device selects CUDA. Jobs submitted through Avatar Studio use its existing CUDA worker.

On an Intel Core i7-10870H, the complete Russian take took 36.4 seconds on Windows and 34.2 seconds on Ubuntu under WSL. The 5-second English take took 17.4 and 19.2 seconds respectively. All 480 decoded mouth openings matched across systems. Both Windows CPU files matched the SHA-256 of their CUDA counterparts. [Environment, timings and media hashes](../../../docs/oss/BEACON_CPU_RESULTS.json)

### Try phonetic mouth shapes

Use `--rhubarb PATH_TO_RHUBARB` with `--audio narration.wav` for the experimental seven-shape renderer. It uses the phonetic recognizer with one CPU thread. The six speech shapes and the idle shape are timed against the WAV supplied to FFmpeg. For the fifteen-second Creative Library acceptance, supply the exported take through `FACTORY_BEACON_PHONETIC_CLIP` and its source WAV through `FACTORY_BEACON_NARRATION`. The [qualification and exact resource list](../../../docs/oss/RHUBARB_QUALIFICATION.md) describe the isolated-phone result and its scope.

For speech synthesized with Piper, use `--piper-alignment PATH_TO_ALIGNMENT_JSON` and the matching `--audio`. The renderer verifies the audio digest and sample count. It samples the native token durations at 24 fps and maps the qualified RU/EN tokens to the same six drawings and idle pose. Stress moves toward the following phone, length marks and word spaces hold the preceding shape, and diphthongs change shape halfway through their span. An unknown token produces an error before publishing the clip. Use `FACTORY_BEACON_ALIGNED_CLIP` for the corresponding Creative Library acceptance. These drawing rules are authored for Beacon. Visual preference still needs a listener and viewer. [Timing export and joined WAV](../../voice-listening/README.md#export-phoneme-timing-with-the-audio)
