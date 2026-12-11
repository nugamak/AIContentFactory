# Stage framing feedback in ShotPlan

The stage editor lists markers outside the horizontal field of view as the operator changes the lens, aspect ratio, coordinates or camera target. It uses the same horizontal gate and angle as the existing map cone. The status text is available to browser assistive technology and also updates from typed coordinates. Adaptive framing hides the hint until a concrete gate is selected. The stage supplies 2D reference points. Coverage for a complete character or prop would require its dimensions and vertical placement.

## Reuse decision

The [MIT Scene rig at its pinned revision](https://github.com/p10node/scene/blob/643bd4c62cd939c9cdd7315838cac0a3b002673f2055e91237692d7f14659d2f/src/engine/rig.ts) uses a fixed 36 × 20.25 mm gate for its projection. Factory's 9:16 gate is 13.5 × 24 mm on the same sensor. Three.js 0.187.0, already available in Factory pose tooling, served as the reference for projecting stage points across all three Factory gates in the [numerical audit](https://github.com/nugamak/AIContentFactory/pull/140). The shipped hint adapts the projection approach using the stage's existing cone and two planar coordinates. The browser build needs no new dependency, upstream source files or demo assets. Scene's article and illustration terms remain in the [separate content license](https://github.com/p10node/scene/blob/643bd4c62cd939c9cdd7315838cac0a3b002673f2055e91237692d7f14659d2f/LICENSE-CONTENT.md).

## Verified outcome

The [browser test](../../frontend/e2e/stage-framing.spec.ts) ran against the built application, real Factory API and an isolated migrated database in Windows Edge. A synthetic workshop scene placed Mira at `(0, -1.6)`, Tavi at `(0.1, -1.6)` and the lamp at `(0.6, -1.6)`, with the camera at `(0, 3)` and an 89 mm lens. The 16:9 view produced no outside markers. The 9:16 view listed the lamp while focused on Mira. Focusing on the lamp identified Mira as outside. Switching to Tavi put the lamp outside again. In adaptive mode the hint cleared. Saving 9:16 and reopening after a reload brought the lamp hint back.

The saved storyboard `076e734e-a54a-4d0b-b448-10f20c09fcc3` v1 has document SHA-256 `22286d1d8854cc4b2c1a6cb9c52b433c99f0dc22da5855f40bba4fcbe1fbf491`. Its compiled gate is `[13.5, 24]` mm, its horizontal field of view is 8.67° and the camera faces the primary character at yaw 0°. The fixture and build passed with eight Playwright cases in 27.3 s, including the seven existing Creative Library tests.
