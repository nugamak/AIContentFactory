# Preparing an authored front portrait

The optional [portrait tool](../../tools/pose-motion/portrait_crop.py) calls LivePortrait's pinned affine crop with five points supplied by the artist. It writes a 256×256 PNG and a receipt with source and output digests, the transformed points, and the forward and inverse matrices. For the original Beacon robot, that PNG passed as a front reference through a real 15-second Creative Library cut on Windows and Ubuntu.

## What ran

Four asymmetric drawings covered rotation from -33° to +24°, translation and changes in scale. Each crop retained its five differently colored landmarks and all four marked head extremities. The largest source-space round-trip error was below 0.000024 pixel. The two eyes differed in height by up to 2.29 pixels after leveling. The algorithm uses the line from the eye midpoint to the mouth midpoint, so small facial asymmetry affects roll. All four decoded crop digests matched across platforms. A mismatched image digest, collapsed points, swapped eyes and an out-of-bounds point each failed before producing an output. [Measurements](PORTRAIT_CROP_RESULTS.json)

The two systems independently cropped the same Beacon drawing and obtained the same PNG digest. Each system rendered and replayed its 15-second cut, verified the eye colors at the first and last frame of all three shots, refused a foreign account's character read, and refused another export after withdrawal. The two OS-specific encoded MP4s have separate hashes. [Acceptance](../../tests/acceptance_portrait_crop.py)

## Reproduce with original artwork

Use the raw bytes of the upstream `crop.py` and `rprint.py` from the revision below in a separate directory. The tool verifies both Git blobs. Install OpenCV and NumPy in the operator environment. The Beacon example also uses Pillow. Its five coordinates follow the stored pixel orientation and are ordered from the viewer's perspective: left eye, right eye, nose guide, left mouth corner and right mouth corner. For an original image, supply these positions in a JSON object with `points` and `image_sha256`. Crop scale is relative to the extent of those landmarks. Inspect forehead and chin framing when preparing a new character. [Geometry source](https://github.com/KlingAIResearch/LivePortrait/blob/9b294b3d0536135442ea73cb01e6cb3ca7029dd3/src/utils/crop.py) · [Print helper](https://github.com/KlingAIResearch/LivePortrait/blob/9b294b3d0536135442ea73cb01e6cb3ca7029dd3/src/utils/rprint.py)

```text
python tools/pose-motion/portrait_crop.py PINNED_SOURCE IMAGE.png POINTS.json NEW_CROP --scale 3.4
python tools/oss-probes/liveportrait_crop.py PINNED_SOURCE --beacon NEW_BEACON_CROP
```

In Creative Library, add the resulting PNG to the fictional character as a front image with its actual rights evidence and bind that version to the shot. To run the fixture acceptance directly, point `FACTORY_BEACON_FRONT_CROP` at the generated Beacon crop directory, set `FACTORY_FFMPEG_DIR` to the directory containing FFmpeg and ffprobe, and run `python -m pytest -q tests/acceptance_portrait_crop.py`.

## Detector and model rights

LivePortrait publishes the geometry under MIT. Its default human cropper initializes a detector and a dense landmark runner and requests InsightFace's 106 points. Its license expressly directs commercial users to replace the restricted InsightFace detection models. The standalone tool uses the geometric operation with operator-supplied points. A full portrait-animation provider still needs separate commercial model and identity qualification and a real animated output. [Default cropper](https://github.com/KlingAIResearch/LivePortrait/blob/9b294b3d0536135442ea73cb01e6cb3ca7029dd3/src/utils/cropper.py) · [License and model terms](https://github.com/KlingAIResearch/LivePortrait/blob/9b294b3d0536135442ea73cb01e6cb3ca7029dd3/LICENSE)

OpenCV Zoo explicitly applies MIT to all files in its YuNet directory. The selected March 2023 ONNX pointer gives a size of 232,589 bytes and its exact digest is in the receipt. The linked training recipe uses WIDER Face and describes relabeling its training set with RetinaFace. The dataset publisher's card lists CC BY-NC-ND 4.0. How those terms apply to commercial use of this released checkpoint remains an open rights question for Factory. The detector review covered the wrapper, notices and model pointer. The test used the original artwork and authored positions. [Zoo model scope](https://github.com/opencv/opencv_zoo/blob/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_detection_yunet/README.md) · [Model pointer](https://github.com/opencv/opencv_zoo/blob/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_detection_yunet/face_detection_yunet_2023mar.onnx) · [Training recipe](https://github.com/ShiqiYu/libfacedetection.train/blob/a61a428929148171b488f024b5d6774f93cdbc13/README.md) · [Dataset card](https://huggingface.co/datasets/CUHK-CSE/wider_face/blob/833d07e7bf3860f294242312fe95eed0561eeb17/README.md)
