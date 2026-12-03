# A 3D speaking portrait for Daily

The standalone exporter takes a Piper WAV and its native phoneme timings and writes an animated glTF 2.0 bust. Six mouth shapes and a resting pose are driven at 24 fps. The matching MP4 can be used as a character action in Daily. The user can also open the glTF in a 3D editor. It contains the meshes, six speech targets per animated mesh and the speech animation. Audio is supplied separately. [Exporter](../../tools/pose-motion/fixtures/makehuman_speech.py) · [Offline viewer and encoder](../../tools/pose-motion/fixtures/render_makehuman_speech.mjs)

## Asset provenance and scope

Use the `base.obj` from MPFB revision `d9648f3257a0b9712281d466245f30d656250154`. The OBJ header credits Data Collection AB, Joel Palmius and Jonas Hauquier and identifies its CC0 release. The project's license specifies CC0 for bundled graphics and GPLv3 for application code. The exporter reads the body faces and the two eye-joint locations; the eyes and material are procedural. The cropped bust uses the shared hm08 head shape. The trial uses original synthetic speech and no portrait photograph. [OBJ](https://github.com/makehumancommunity/mpfb2/blob/d9648f3257a0b9712281d466245f30d656250154/src/mpfb/data/3dobjs/base.obj) · [License scope](https://github.com/makehumancommunity/mpfb2/blob/d9648f3257a0b9712281d466245f30d656250154/LICENSE.md) · [CC0](https://github.com/makehumancommunity/mpfb2/blob/d9648f3257a0b9712281d466245f30d656250154/LICENSE.ASSETS.md)

The second input is the `visemes02` target directory at revision `7eaba3453134385bb5ea9811ef0b33b85b4b556d`. Its files identify base-mesh vertices and relative offsets. Place `viseme_PP.target`, `viseme_I.target`, `viseme_E.target`, `viseme_aa.target`, `viseme_O.target` and `viseme_U.target` beside `base.obj`. Retain both upstream licenses with the inputs. The exporter checks all seven Git blobs before using the geometry. The six targets map onto the existing A–F timing track. The mapping groups several distinct phones. The held mode switches poses at speech events and the blended mode smooths transitions. Realistic skin and human motion preference remain open. [Targets](https://github.com/makehumancommunity/extra-targets/tree/7eaba3453134385bb5ea9811ef0b33b85b4b556d/assets/visemes02/targets/visemes) · [License](https://github.com/makehumancommunity/extra-targets/blob/7eaba3453134385bb5ea9811ef0b33b85b4b556d/LICENSE) · [Community asset catalogue](https://static.makehumancommunity.org/assets/assetpacks/index.html)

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

## Compare continuous articulation

Pass `--blend` to the same glTF exporter to blend adjacent speech shapes. The six target weights are sampled at the 24 fps frame centres and interpolated linearly between them. The current frame supplies half of the weight and each neighbour supplies a quarter. At resting frames and on the lip closure for “p”, “b” and “m”, the full weight stays with the original pose. The WAV and Piper event clock are shared with the held-pose version. Three.js read back every sampled weight from the resulting glTF. The Khronos validator reported zero errors and zero warnings on both platforms.

| Fifteen-second take | Distinct visible poses | Frames with an intermediate weight | Mouth change between consecutive frames, P95, held / blended | Windows Daily SHA-256 | Ubuntu Daily SHA-256 |
|---|---:|---:|---:|---|---|
| Denis, RU | 38 | 146 / 360 | 16.09 / 11.36 | `e2f2514b4480082473d022bba2e651cc793ca7307528deb7aa65f8d25692e5ba` | `73ec3ea2009c6cb38bb45a0136c1ffe27dad6c00e193388ced91ffd0f909d100` |
| Joe, EN | 36 | 144 / 360 | 15.78 / 11.11 | `1de4cc644a078cdb98b40a6d50c048844d0082ce59714930bd207af1b7f92579` | `de81acf2ce41b065e336c8062a064e8b7746e7a02b643d03eb17cfca57dae4de` |

Mouth change is mean absolute difference in 8-bit luma within the same 112×64 mouth rectangle, calculated for the 359 adjacent frame pairs of each encoded source. The metric describes the delivered recipes. The held and blended intermediates use x264 CRF 18 and 10 respectively. At CRF 18, one frame of the Russian blended Daily master was closer to a neighbouring mouth template after re-encoding. Lowering the intermediate compression restored the expected classification on all 360 frames in each of the four final RU/EN masters. Audio lag was zero samples for all twelve utterances and the minimum zero-lag correlation was 0.995006. All four passed the same queue, replay, account-isolation and withdrawal checks.

To reproduce the table, run the Daily acceptance above once for the blended take, then supply `--step-take HELD_RENDER` to the verifier. Windows and Ubuntu produced identical animated glTF files, SHA-256 `a4ddf4c961dc724a43ed94eec3091c66dbb93c249108cdb580779b5d863b5c4e` for RU and `b5ee1b7f466ebb6d562a0d6abf3ccf1b73498369cda89afc19e70530373329c9` for EN. The side-by-side screening clips in `Documents/Codex/AIContentFactory-Daily-Speech-20261203/Terracotta` use the actual Windows Daily masters and one copy of their narration. The left panel holds each original pose. The right panel blends them.

The preceding measurements describe the skin-only baseline. Pass `--skin-only` to reproduce that geometry.

## Teeth and tongue

The exporter now includes the CC0 `teeth_base` and `tongue01` meshes, their diffuse textures and six synchronized morph targets on the face, teeth and tongue. The teeth use 3,868 three-point bindings. The 226 tongue vertices take their positions directly from hm08 helpers. Size the dental offsets on the neutral head once. Repeating that step as the jaw opened moved the upper arch by up to 6.82 mm in the prototype. With the neutral size fixed, all 1,984 upper vertices stay in place and the 1,884 lower vertices follow the jaw. The editable glTF embeds the textures. Play the matching narration WAV alongside it. [Original files, notices and digests](../../tools/pose-motion/fixtures/assets/makehuman-mouth/README.md) · [Helper-group definitions](https://github.com/makehumancommunity/mpfb2/blob/d9648f3257a0b9712281d466245f30d656250154/src/mpfb/data/mesh_metadata/basemesh_vertex_groups.json)

Use the export and Daily commands above with the original 15-second Denis and Joe recordings. Use `--blend` for smooth transitions, then repeat without it for held poses. Set `FACTORY_REFERENCE_CUT_VIDEO_CRF=18` in the Daily worker environment for both versions. The oral reference uses lossless x264 encoding of the intermediate YUV frames. With the default final compression, English frame 274 (zero-based) resembled a neighbouring blended pose. The matched CRF 18 masters passed the original classifier on every frame.

| Pose in the 480 × 600 source | Pixels influenced by teeth | Pixels influenced by tongue |
|---|---:|---:|
| Rest (X) | 77 | 0 |
| Closed lips for p/b/m (A) | 9 | 0 |
| Open /a/ (D) | 519 | 809 |

These counts compare the same view with one oral mesh enabled and disabled. A pixel counts when any RGB channel changes by at least four levels. The effect stayed within the mouth region on every sampled pose. Blended Russian produced 38 distinct poses, English 36. Nine pixels retained a measurable contribution from the teeth at bilabial closure.

Windows and Ubuntu each completed four queued Daily exports at 480 × 854, 24 fps. Khronos reported zero errors and warnings and the viewer checked the weights of all three animated meshes on all frames. All eight final masters reproduced 360/360 poses. All 24 utterance comparisons measured zero samples of lag with minimum correlation 0.995006. The paired before/after screenings share their respective final master's AAC stream. The separate offline motion ballot compares held and blended versions of the fitted portrait and awaits human ratings. [Per-master measurements and hashes](MAKEHUMAN_MOUTH_RESULTS.json) · [Build and score the ballot](../../tools/voice-listening/README.md#compare-portrait-motion)

## Consonant shapes

The current speech mapping uses the I shape for several consonants. Four further CC0 targets at the same extra-targets revision were fitted to the same neutral geometry. The probe counts positive-duration phones in the original WAV alignments. It also measures how far the tongue moves after accounting for a rigid lower jaw fitted by least squares to all 1,884 lower dental vertices. Windows and Ubuntu agreed to four decimal places in millimetres. [Target directory](https://github.com/makehumancommunity/extra-targets/tree/7eaba3453134385bb5ea9811ef0b33b85b4b556d/assets/visemes02/targets/visemes) · [CC0 dedication](https://github.com/makehumancommunity/extra-targets/blob/7eaba3453134385bb5ea9811ef0b33b85b4b556d/LICENSE)

| Target and sampled phone family | Events in Denis / Joe | Max face difference from I (mm) | Max tongue motion (mm) | Max tongue motion relative to fitted jaw (mm) |
|---|---:|---:|---:|---:|
| FF, /f v/ | 9 / 6 | 7.2111 | 0 | 0 |
| TH, /θ ð/ | 0 / 7 | 9.0697 | 1.3928 | 0.2398 |
| DD, /t d/ | 15 / 17 | 8.1173 | 0.7616 | 0.1689 |
| nn, /n/ | 7 / 10 | 7.8237 | 0.7616 | 0.1689 |

Upper teeth remained fixed for all four candidates. DD and nn produced identical displacements at every tongue vertex, while their face positions differed by up to 3.1969 mm. FF changes the face with stationary teeth and tongue, and the two recordings contain 15 examples for a first bilingual labiodental trial. The seven English TH events provide a separate test for visible tongue placement. The eight qualified masters and their blind ballot use the original six speech shapes.

To reproduce, place the four original `viseme_FF.target`, `viseme_TH.target`, `viseme_DD.target` and `viseme_nn.target` files in the portrait asset directory and run the [pinned fitting probe](../../tools/pose-motion/fixtures/measure_makehuman_consonants.py) against both existing narration directories.

```text
python tools/pose-motion/fixtures/measure_makehuman_consonants.py ASSETS RU_VOICE EN_VOICE
```
