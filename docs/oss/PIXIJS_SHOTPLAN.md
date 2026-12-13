# PixiJS stage hit targets

## Source reviewed

Rank 26, repository ID `7741856`. The `v8.23.0` release tag and npm `gitHead` both resolve to `1e707686d00a2a8cd6432b047e56034fc7e7a909`. The [MIT license](https://github.com/pixijs/pixijs/blob/1e707686d00a2a8cd6432b047e56034fc7e7a909/LICENSE) requires the copyright and permission notice on copies. The trial draws its own circles and lines. It loads no upstream example images, fonts or model weights and does not redistribute the npm bundle.

[EventSystem](https://github.com/pixijs/pixijs/blob/1e707686d00a2a8cd6432b047e56034fc7e7a909/src/events/EventSystem.ts) normalizes browser pointer events. [EventBoundary](https://github.com/pixijs/pixijs/blob/1e707686d00a2a8cd6432b047e56034fc7e7a909/src/events/EventBoundary.ts#L479) searches the display tree from topmost children and uses inverse world transforms to test an explicit local `hitArea`. [Circle.contains](https://github.com/pixijs/pixijs/blob/1e707686d00a2a8cd6432b047e56034fc7e7a909/src/maths/shapes/Circle.ts#L164) is the relevant geometry. The upstream [EventBoundary suite](https://github.com/pixijs/pixijs/blob/1e707686d00a2a8cd6432b047e56034fc7e7a909/src/events/__tests__/EventBoundary.test.ts) exercises event behavior. The optional [AccessibilitySystem](https://github.com/pixijs/pixijs/blob/1e707686d00a2a8cd6432b047e56034fc7e7a909/src/accessibility/AccessibilitySystem.ts) creates separate DOM controls for Canvas accessibility. Factory's ShotPlan already has native labels, a marker selector, editable X/Z inputs and an SVG containing three or four markers.

## Component run on Windows

The [local probe](../../tools/oss-probes/pixijs_stage_probe.cjs) added the published PixiJS bundle to a local Edge 159 page. Its WebGL backend reported Intel UHD Graphics through ANGLE/D3D11. The two scene widths were 400 and 280 CSS pixels. Both runs drew four points on an authored nine-line grid and compared default `Graphics` hit testing to a 12 CSS-pixel `Circle` hit area. They dispatched browser mouse and emulated touch to the same camera at +10 px. The +16 px touch remained outside. At identical coordinates the topmost marker won.

| Mode at both widths | Centre | +10 CSS px | +16 CSS px |
| --- | --- | --- | --- |
| Painted circle only | Camera | Empty | Empty |
| Separate hit area | Camera | Camera | Empty |

On this machine the two WebGL initializations took 68.5 and 65.7 ms. The stock minified IIFE was 912,519 bytes and 256,944 bytes gzipped. These samples describe the Windows probe and stock bundle. A production tree-shaken build and WebGPU were outside this comparison. The bundle SHA-256 was `a2c8ff6d25df3c712e87c7e4a2ddd9e2e2387e2fba01ee9f26d935ed183c0a3b`. The browser made zero HTTP requests.

Reproduce with Node and an existing Playwright installation. Fetch the exact upstream package with `npm pack pixi.js@8.23.0` in a temporary directory, verify the npm integrity `sha512-RkWSwo+mAR0d7MKnJ20IjKkWGPdFh1C0adBRYYLa+SGdxTfbrr6RnQyZZRwjBaG/bDAIQqgBcTBbiNsN6iKFVQ==`, then extract `package/dist/pixi.min.js`. Invoke the probe with the bundle path, the path to `frontend/node_modules/playwright`, Edge executable path and an output directory. It writes the two rendered PNGs and a JSON receipt.

## Factory change

**ADAPT the hit-area approach.** A +10 px touch on the camera at a 390 px viewport in the original ShotPlan left the actor selected. Factory's SVG maps marker centers into screen coordinates and uses a 12 CSS-pixel radius to select the closest marker when the pointer misses the painted dots and labels. A direct hit on a visible marker retains priority and equal fallback distances follow the paint order. The existing SVG and DOM handlers cover the four markers, keyboard controls and pointer capture. The published PixiJS bundle stays in the isolated benchmark.

The browser regression exercises the bound camera and original actor coordinates, explicit placement on empty stage space, an overlapping target, and reopening a new saved storyboard version. Windows Edge passed this test and seven existing Creative Library tests. Type checking, the frontend build and the portfolio verification also passed. The change concerns authoring input and retains the stored stage schema and render contract. The portfolio check reports 195 documentation-only, 41 source-only and 65 runtime-evidenced repositories across the 301 registered GitHub sources.
