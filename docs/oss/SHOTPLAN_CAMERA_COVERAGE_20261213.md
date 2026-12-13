# ShotPlan camera guide at the back of the stage

The previous SVG drew both camera rays to a fixed radius of five metres. The framing hint already evaluated the full horizontal gate. At 7.8 m inside the stage, the aim point could sit beyond the illuminated sector even when the status listed no outside markers. The diagram now extends its existing triangle through the stage and clips it at the floor grid. The guide still describes marker positions in the horizontal plane. It does not predict full-object silhouettes, vertical coverage, depth of field or generation output.

## Independent optics reference

The Windows control ran [Three.js `0e5031993fafa522200cfee7dc6a177009c96198`](https://github.com/mrdoob/three.js/tree/0e5031993fafa522200cfee7dc6a177009c96198) (188dev), using only `PerspectiveCamera.getViewBounds` and `Vector3.project` in the exact `build/three.core.js` module. This module has Git blob `f493ec4e97d6eb49687efe6b755c7148da6aa8e5` and SHA-256 `4af944aed216d294bd8540db25e24d6aa05e86ec9a8b24d645ac13a2a26541c1`. The [camera implementation](https://github.com/mrdoob/three.js/blob/0e5031993fafa522200cfee7dc6a177009c96198/src/cameras/PerspectiveCamera.js) and [MIT terms](https://github.com/mrdoob/three.js/blob/0e5031993fafa522200cfee7dc6a177009c96198/LICENSE) are pinned. The local module runs in Node without GPU, accounts, packages or media assets. Factory uses its existing lamp, characters, gate calculation, and SVG. The app does not import the comparison module.

Across the existing nine 24/50/85 mm controls at 16:9, 9:16 and 1:1, the largest gate delta was `7.11e-15 mm`. The largest angular delta was `0.00481°` against Factory's two-decimal angles. A separate 89 mm trial aimed the camera from `(0, 4)` at the primary character at `(0, -3.8)`. The lamp was at `(0.6, -3.8)`. Three.js marks a point visible horizontally when its absolute normalized X coordinate is at most 1.

| Frame | Primary normalized X | Lamp normalized X | Lamp center |
| --- | ---: | ---: | --- |
| 16:9 | 0 | 0.38034 | Inside |
| 9:16 | 0 | 1.01425 | Outside |

The existing browser test now checks the actual SVG fill at those two grid points, the live hint, changing the camera target, the adaptive view, saving and reopening. The pre-fix Windows Edge run failed the first guide check in 16:9 although the live hint was empty. After the fix the same regression check, the existing trigger hit and travel tests, and the Creative Library tests passed in Windows Edge. No change to plan storage or compiled output is needed.

## Reproduce

Save the [exact module](https://raw.githubusercontent.com/mrdoob/three.js/0e5031993fafa522200cfee7dc6a177009c96198/build/three.core.js) in a temporary directory as `three.core.mjs`, verify the SHA-256 above and run the pinned probe from the repository root.

```text
node tools/oss-probes/three_camera_coverage.mjs PATH_TO_THREE_CORE_MJS docs/oss/OPEN_STORY_OPTICS.json
```

With a built frontend and a localhost Factory server on an isolated seeded database, set `BASE_URL` and use the existing Playwright setup in `frontend`.

```text
node node_modules/@playwright/test/cli.js test e2e/stage-framing.spec.ts e2e/stage-hit-area.spec.ts e2e/creative-library.spec.ts
```
