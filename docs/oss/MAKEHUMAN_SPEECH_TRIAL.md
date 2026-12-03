# A 3D speaking portrait for Daily

The standalone exporter takes a Piper WAV and its native phoneme timings and writes an animated glTF 2.0 bust. Six mouth shapes and a resting pose are driven at 24 fps. The matching MP4 can be used as a character action in Daily. The user can also open the glTF in a 3D editor. It contains the mesh, six morph targets and the speech animation. Audio is supplied separately. [Exporter](../../tools/pose-motion/fixtures/makehuman_speech.py) · [Offline viewer and encoder](../../tools/pose-motion/fixtures/render_makehuman_speech.mjs)

## Asset provenance and scope

Use the `base.obj` from MPFB revision `d9648f3257a0b9712281d466245f30d656250154`. The OBJ header credits Data Collection AB, Joel Palmius and Jonas Hauquier and identifies its CC0 release. The project's license specifies CC0 for bundled graphics and GPLv3 for application code. The exporter reads the body faces and the two eye-joint locations; the eyes and material are procedural. The cropped bust uses the shared hm08 head shape. The trial uses original synthetic speech and no portrait photograph. [OBJ](https://github.com/makehumancommunity/mpfb2/blob/d9648f3257a0b9712281d466245f30d656250154/src/mpfb/data/3dobjs/base.obj) · [License scope](https://github.com/makehumancommunity/mpfb2/blob/d9648f3257a0b9712281d466245f30d656250154/LICENSE.md) · [CC0](https://github.com/makehumancommunity/mpfb2/blob/d9648f3257a0b9712281d466245f30d656250154/LICENSE.ASSETS.md)

The second input is the `visemes02` target directory at revision `7eaba3453134385bb5ea9811ef0b33b85b4b556d`. Its files identify base-mesh vertices and relative offsets. Place `viseme_PP.target`, `viseme_I.target`, `viseme_E.target`, `viseme_aa.target`, `viseme_O.target` and `viseme_U.target` beside `base.obj`. Retain both upstream licenses with the inputs. The exporter checks all seven Git blobs before using the geometry. The six targets map onto the existing A–F timing track. The mapping groups several distinct phones and uses abrupt changes. Viewer preference, realistic skin, and continuous articulation remain open. [Targets](https://github.com/makehumancommunity/extra-targets/tree/7eaba3453134385bb5ea9811ef0b33b85b4b556d/assets/visemes02/targets/visemes) · [License](https://github.com/makehumancommunity/extra-targets/blob/7eaba3453134385bb5ea9811ef0b33b85b4b556d/LICENSE) · [Community asset catalogue](https://static.makehumancommunity.org/assets/assetpacks/index.html)

The optional renderer calls Three.js 0.180.0 (MIT), Khronos gltf-validator 2.0.0-dev.3.10 (Apache-2.0), provisioned Chromium and local FFmpeg. Projects deploying browser or codec binaries must examine their specific distribution terms. An REA source analysis of the installed validator entry point parsed one JavaScript file with 56 AST nodes. That wrapper calls the compiled Dart validator. The runtime checks exercised the package on the actual exported animation. REA evidence ID `ev_2da829797581e467d7a37e9d4974c5b5f3123d0be27c5c03f8dda767d17bab0f`. [Three.js glTF reader](https://github.com/mrdoob/three.js/blob/r180/examples/jsm/loaders/GLTFLoader.js) · [Khronos validator](https://github.com/KhronosGroup/glTF-Validator) · [Voice and model provenance](OSS_LICENSE_AND_MODEL_RIGHTS.md)

## Reproduce the two takes

Use the [multi-line narration procedure](../../tools/voice-listening/README.md#assemble-several-lines-for-a-daily-video) to produce a matching WAV and alignment. The mesh exporter needs NumPy. Prepare the viewer packages in an isolated folder and use the repository's existing Playwright installation. Put the generated files in new directories.

```text
python tools/pose-motion/fixtures/makehuman_speech.py ASSETS VOICE/narration.wav VOICE/narration.alignment.json ANIMATION --seconds 15
npm install --prefix LOCAL_VIEWER --ignore-scripts --no-audit --no-fund three@0.180.0 gltf-validator@2.0.0-dev.3.10
node tools/pose-motion/fixtures/render_makehuman_speech.mjs ANIMATION VOICE/narration.wav LOCAL_VIEWER/node_modules CHROMIUM FFMPEG RENDER
```

In the Creative Library, add `RENDER/scene.mp4` as a licensed **Action** reference and attach the source evidence to the character. For Daily assign one 15-second shot, vertical 9:16, 480p, select the action and use the matching narration WAV. The trial uses the existing CPU assembly worker. The [acceptance test](../../tests/acceptance_spoken_daily.py) repeats that workflow. Set `FACTORY_SPEAKING_TAKE` to `RENDER`, `FACTORY_NARRATION` to the WAV and `FACTORY_FFMPEG_DIR` to the installed FFmpeg directory.

```text
python -m pytest -q tests/acceptance_spoken_daily.py --basetemp=out/portrait-daily
python tools/pose-motion/fixtures/verify_makehuman_daily.py RENDER DAILY_RESULT VOICE FFMPEG FFPROBE
```

`DAILY_RESULT` is the test output directory that contains `daily.mp4` and `receipt.json`. The verifier checks the dimensions, presentation timestamps, input digests, all 360 decoded mouth poses and the delay for each of the three spoken regions. For this verification use the existing SciPy, NumPy, OpenCV and Pillow media environment.

## Observed results

Both platforms produced identical glTF bytes from the same recordings. The validator reported zero errors and zero warnings. Three.js replayed every animation key against the corresponding Piper frame. The headless renderer cached the seven distinct images seen with the fixed camera and encoded them in their original frame order. A Windows repeat of the render and validation took 5.05 s for RU and 5.28 s for EN. Peak sampled process-tree working sets were 918 and 931 MiB respectively, including shared pages. Chromium used the SwiftShader software WebGL backend. These times cover the provisioned local viewer and first-generation encoding.

| Language | glTF SHA-256 on both systems | Windows Daily SHA-256 | Ubuntu Daily SHA-256 |
|---|---|---|---|
| RU | `23d0eafcb1f8f69a0860f2bc8530703f18463555c7bf810282f7279d990d1d57` | `253eaf337c6dc882561db79afcc0851709d8bc62aa72a2f9c15f60d07fce1c28` | `ed762139a7f957da6af0254dfe25c4f3413ce54f7cdb0a8e5e13e6cbe5e75ade` |
| EN | `57e4ed06b2ad65af84c0a5541603eff82c5e906ed652a5aeabf487b26e47d997` | `26ff889bd7f0add6358856bcd8ce9c53dc119d66d2cfdb3f733cdd438536f783` | `2365ecba62cc05dfb59b3a97330a769d3603d3ac1afcd7a6df1dd69edee68d4f` |

All four 480×854 Daily masters preserved the expected mouth pose on 360/360 frames and showed zero samples of measured audio lag on each utterance. Zero-lag correlation was at least 0.995. Each export passed queue replay after service restart, cross-account refusal and withdrawal of the character's reference. These tests establish delivery and timing for a stylized face. Photorealism and human judgments of lip sync are separate evaluations.
