# Horizontal framing in ShotPlan

## Authoring result

In Creative Library, open Storyboard and add stage placement to a shot. With Structured previs, a fixed ratio, a focal length and the 36 × 24 mm sensor enabled, the stage shows which actor and prop markers are inside the horizontal frame, outside a side boundary or at or behind the camera. The field-of-view cone extends across the eight-metre stage. Changing the lens, aspect ratio, target or marker coordinates updates the result immediately. Reopening a frozen revision recomputes the guide from that revision's saved shot.

The guide projects marker centres on the X/Z plane. Actor height, poses, tilt and occlusion need scene information beyond the saved layout. The display is absent with adaptive aspect ratio, unspecified optics or coincident camera and target.

## Source decisions

| Component | Evidence and decision |
|---|---|
| Factory's Open Story lens and stage adaptation | **INTEGRATED.** Reuse the current 36 × 24 mm sensor fit and versioned world coordinates. The browser's planar test uses the same horizontal gate as the compiled shot and the same camera target. It adds no stored fields or renderer dependency. The existing camera convention and MIT attribution trace to the pinned Open Story code. [Factory compiler](../../factory/backend/creative/compiler.py) · [Original qualification and notice](OPEN_STORY_AND_TAKES.md#stage-placement-in-saved-storyboards) |
| Scene at `643bd4c62cd939c9cdd7315838cac0a3b002673f2055e91237692d7f14659d2f` | **SOURCE_REVIEWED and RUNTIME_TESTED.** The top-down `RigDiagram` derives horizontal FOV from vertical FOV and aspect. `rig.ts` fixes the original preview to a 20.25 mm sensor height. Run the original MIT `vfov` as a reference. **ADAPT** the camera-cone presentation using Factory's saved sensor fit. Scene's fixed height misses 31 portrait and 66 square classifications on the comparison grid. Scene's CC BY content, third-party media and WebGL preview assets are outside the feature. [Rig diagram](https://github.com/p10node/scene/blob/643bd4c62cd939c9cdd7315838cac0a3b002673f2055e91237692d7f14659d2f/src/demos/RigDiagram.tsx) · [Rig optics](https://github.com/p10node/scene/blob/643bd4c62cd939c9cdd7315838cac0a3b002673f2055e91237692d7f14659d2f/src/engine/rig.ts) · [Code licence](https://github.com/p10node/scene/blob/643bd4c62cd939c9cdd7315838cac0a3b002673f2055e91237692d7f14659d2f/LICENSE) |
| Three.js `0.187.0`, tag `r187` at `7e89746a687bb88271253698fa108b1dd59825d0` | **SOURCE_REVIEWED and RUNTIME_TESTED.** The already locked MIT package supplies `PerspectiveCamera`, its camera-space transform and `Vector3.project` as the executable reference. The planar Factory guide needs two coordinates and the existing sensor calculation. Keeping Three.js in the probe avoids a new browser dependency for a 2D diagnostic. No GPU or model weights are needed. [PerspectiveCamera](https://github.com/mrdoob/three.js/blob/7e89746a687bb88271253698fa108b1dd59825d0/src/cameras/PerspectiveCamera.js) · [Vector3](https://github.com/mrdoob/three.js/blob/7e89746a687bb88271253698fa108b1dd59825d0/src/math/Vector3.js) · [Code licence](https://github.com/mrdoob/three.js/blob/7e89746a687bb88271253698fa108b1dd59825d0/LICENSE) |

## Measurements

Node 24.14.1 on Windows compared seven camera placements, five lenses from 1 to 1,000 mm and 81 points for each fixed ratio. All 8,505 classifications and 210 cone edges matched the Three.js camera using Factory's fitted gate. The same probe used the original Scene focal-length function without changing its sensor height.

| Ratio | Factory active gate | Classifications | Mismatches with Scene's fixed sensor height |
|---|---:|---:|---:|
| 16:9 | 36 × 20.25 mm | 2,835 | 0 |
| 9:16 | 13.5 × 24 mm | 2,835 | 31 |
| 1:1 | 24 × 24 mm | 2,835 | 66 |

An eight-metre camera-to-target placement, the exact side boundary, a marker just beyond it and no valid camera direction are covered by the same probe. Source SHA-256 values are `700608904f50b26d04ac162d62a8cfe442c9d1b96f33b2b0396c189f51cdce47` for Scene `rig.ts`, `7264cd21415c95e1895dcd93420705ed47057f401b13d6116a2324533f4b626e` for `RigDiagram.tsx` and `1cc44938885f785649a978ecb6f57c444561381ddab24de19fc59b400009b111` for the npm `PerspectiveCamera.js`.

The same locked Vite build measured the Creative Library chunk at 19.73 kB gzip on main `e3f9f4c` and 20.17 kB gzip with the guide.

To reproduce, install the locked Three.js with `npm ci --prefix tools/pose-motion` and save Scene's pinned `rig.ts` under an ignored path. Run `node --experimental-strip-types tools/oss-probes/compare_stage_framing.mjs <path-to-rig.ts>`.

The Windows runs passed the frontend build and four unit tests, ten Creative Library API tests and all seven Creative Library Edge tests on a fresh seeded database. The stage scenario changed the frame ratio, moved a prop behind the camera, dragged the camera, froze two revisions and reopened each with its own horizontal framing result.
