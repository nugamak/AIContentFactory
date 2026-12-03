# Authored gesture references

This optional offline tool transfers arm gestures between two planar skeletons. It takes named shoulder, elbow and hand positions, interpolates joint rotations, and calls Three.js `SkeletonUtils.retarget` at 24 fps. Each target shoulder stays anchored and each arm keeps its own segment lengths. The result is a silent H.264 action reference suitable for Creative Library.

## Render a sample

Use Node.js 20.6 or later and an FFmpeg build with the `ass` filter and `libx264`. From the repository root, install the locked package once and render with the local FFmpeg executable. The output parent must exist. Choose a new output directory for each export.

```powershell
npm ci --prefix tools/pose-motion --ignore-scripts --no-audit --no-fund
node tools/pose-motion/render.mjs --poses docs/oss/OWNED_POSE_REFERENCE_RESULTS.json --rig tools/pose-motion/demo-rig.json --sequence rest,wave,present,rest --seconds 5 --ffmpeg C:/path/to/ffmpeg.exe --out gesture-take
```

On Linux, pass the local executable path such as `/usr/bin/ffmpeg`. Allowed durations are 5 and 15 seconds. The `gesture-take/motion` directory contains the MP4, the per-frame landmarks, a receipt with input and output hashes, and a separate timing file. The Node peak RSS in that file covers the Node process. FFmpeg runs as a child process.

To supply poses, use a JSON object with a `shoulder_elbow_hand` map, either at the root or under `authoring` as in the sample. Each pose has two arms in a consistent order, each containing three `[x,y]` points from shoulder to elbow to hand. Coordinates increase rightward and downward. The comma-separated sequence places poses at equal intervals and includes both endpoints. The target rig supplies canvas dimensions, both shoulder anchors, and independent upper and lower arm lengths. The current tool transfers joint directions in the image plane. Extracting landmarks from photos or performance video and animating a textured character are separate tasks.

## Use the clip in Factory

To change the depth of an arm during a take, pass `--layers FILE`. The JSON names the exact pose sequence and its changes. Start at pose key 0. For each change, list `left`, `torso` and `right` from back to front. Left is the first arm in the rig. The order holds up to the first video frame at or after the next specified key. The MP4 uses that order, the landmark file includes the corresponding frame numbers, and the receipt pins the track bytes. [Example input](fixtures/beacon-depth.json) · [Examples with narration and motion](fixtures/README.md)

In the intended ContentAccount, open Creative Library and edit a fictional character. Select the local MP4, choose **Action**, enter its duration and the rights evidence for the supplied material. Bind the file and save the character version. Select the action reference for the shot when preparing a reference cut. The library accepts local files up to 4 MiB. The render receipt identifies the input bytes. Publication uses the existing Review and Social Hub flow.

Reproduce the geometry and end-to-end checks from the repository root with FFmpeg and ffprobe configured for Factory.

```text
node --test tools/pose-motion/motion.test.mjs
python -m pytest -q tests/acceptance_pose_motion.py
```

The adapter uses the unmodified MIT-licensed Three.js npm package 0.187.0. Its local runtime is independent of the Factory frontend bundle. Retain the package's copyright and license when redistributing Three.js. The source poses and target armature in the demonstration are Factory-authored. [Pinned addon source](https://github.com/mrdoob/three.js/blob/7e89746a687bb88271253698fa108b1dd59825d0/examples/jsm/utils/SkeletonUtils.js) · [Upstream MIT license](https://github.com/mrdoob/three.js/blob/7e89746a687bb88271253698fa108b1dd59825d0/LICENSE)

For a front reference, five artist-supplied landmarks can level and crop an original portrait into a square PNG. The tool takes the exact image digest and produces the inverse transform for mapping results back to the source. [Operator commands, input format and measured framing](../../docs/oss/PORTRAIT_CROP_QUALIFICATION.md)
