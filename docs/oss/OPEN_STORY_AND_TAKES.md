# Exact Open Story source and selective Daily edits

## Source identity and component decisions

The supplied project is [sirlifehacker/open-story at 6a0652d](https://github.com/sirlifehacker/open-story/tree/6a0652dd21fd44cfa6d316bb759ec42f3347d527), GitHub repository 1481308060. Its December 4 pin is an addition to the December 3 upstream snapshot. [openstory-so/openstory at 1cbca38](https://github.com/openstory-so/openstory/tree/1cbca38ee6e6dc4b2c4c7bd78604e061747080ce) is repository 1046009292. Its input-manifest comparison informed the earlier revision preview. The [supplied locator crosswalk](SUPPLIED_URL_CROSSWALK.csv) covers the project URLs in the current request, the two available Factory briefs with literal URLs, and the explicit owner/repo list in the OSS harvest brief. It contains 34 exact upstream identities, the Factory destination and 32 external URLs. Ten external URLs have exact register matches. The other 22 remain listed with their original URLs as design/product references.

| Component at the supplied revision | Factory counterpart and decision |
|---|---|
| [app-ui.js, stage drawing and coordinate conversion](https://github.com/sirlifehacker/open-story/blob/6a0652dd21fd44cfa6d316bb759ec42f3347d527/src/app-ui.js#L79) and [app-core.js, subject and pose](https://github.com/sirlifehacker/open-story/blob/6a0652dd21fd44cfa6d316bb759ec42f3347d527/src/app-core.js#L169) | The stage locates cast, props and camera in common world coordinates. ShotPlan currently stores subject, target and spatial direction as text. Next isolate the world-to-stage transform and camera frustum using two Factory subjects and one prop. Keep the shot version as owner of the placement. |
| [app-core.js, usedFor and opt](https://github.com/sirlifehacker/open-story/blob/6a0652dd21fd44cfa6d316bb759ec42f3347d527/src/app-core.js#L130) | Adapted the spherical sensor fit and both field-of-view angles into the existing Python compiler. In Creative Library choose structured previs, a fixed aspect ratio, an explicit focal length and the 36 × 24 mm sensor. Compile or freeze to see both angles and export the active gate in the camera plan. At 50 mm the horizontal angle is 39.60° for 16:9 and 15.38° for 9:16. The original JS functions ran under Node with a spherical lens and a full-frame test body. All [nine reference cases](OPEN_STORY_OPTICS.json) are checked through the Factory preview API. |
| [Depth of field and framing](https://github.com/sirlifehacker/open-story/blob/6a0652dd21fd44cfa6d316bb759ec42f3347d527/src/app-core.js#L191) | Shot size, camera height, subject distance, iris and near/far focus can enrich Director Rules. Defer focus ranges until ShotPlan has explicit distance and aperture. |
| [Lighting, lens setup and still preview](https://github.com/sirlifehacker/open-story/blob/6a0652dd21fd44cfa6d316bb759ec42f3347d527/src/app-ui.js#L399) and [WebGL engine](https://github.com/sirlifehacker/open-story/blob/6a0652dd21fd44cfa6d316bb759ec42f3347d527/src/engine.js) | The still renderer consumes the staged pose, lens and current location light. Factory has authored lighting cues and a Director continuity model. The full stage needs scene geometry, a WebGL surface and its own preview QA. Source inspected. |
| [frameText, buildSegs and plainPrompt](https://github.com/sirlifehacker/open-story/blob/6a0652dd21fd44cfa6d316bb759ec42f3347d527/src/app-core.js#L248) | Staged subject and camera geometry generate framing and focus language. Preserve Factory's bilingual compiler, card provenance and provider capability checks. Consider an optional computed framing cue once stage positions exist. |

The transferred camera calculation carries the [upstream MIT notice](../../factory/backend/creative/licenses/open-story.txt). The separate [asset terms](https://github.com/sirlifehacker/open-story/blob/6a0652dd21fd44cfa6d316bb759ec42f3347d527/ASSETS.md) grant MIT use of sets, material/sky/plant images, the invented car and prompts. They limit Mara, Don, the film character and associated files to uses within the original tool or forks and captures of it. The acceptance films use Factory's Beacon.

## Daily workflow

### Stage placement in saved storyboards

In Creative Library, open Storyboard and add stage placement to a shot. Drag the cast, named prop and camera in the eight-metre square, or use the marker selector and X/Z inputs. Choose the camera target. Structured previs can show the horizontal lens cone for a fixed aspect ratio and a specified sensor and focal length. Compile the prompt to compare changes, then freeze and reopen either revision. Coordinates and character revisions also travel in the pinned Daily production packet. This is a top-down planning preview. Image synthesis, cast facing, occlusion and light simulation are separate capabilities.

The Factory compiler adapts the planar yaw calculation from the pinned open-story source. The UI converts SVG coordinates to metres and uses the existing full-frame gate convention. Factory roles reference versioned Creative Library characters. All stage markers are drawn locally. The upstream cast and example images are excluded.

The Windows Edge acceptance test dragged the camera, adjusted Z by keyboard, compiled, froze two revisions and reopened both in the UI. The camera moved from (0, 3) to (2, 2) m while its target stayed at (2, −2) m. Yaw changed from 21.8014° to 0°. Inspect the [two frozen digests and layouts](STAGE_PLACEMENT.json) and [second preview](STAGE_PLACEMENT.png). The API tests cover missing cast, invalid focus, bounds, old documents and exact Daily packet replay after another camera revision. Reproduce with `pytest tests/test_creative_library.py tests/test_social_daily.py tests/test_selective_takes.py` and the live Playwright test named `stage placement survives dragging`.

### Set actor facing in a shot

Select one of the actor markers in Stage placement and enter **Facing, °**. Zero points down the stage along +Z and 90 points right along +X. An arrow follows the selected heading as the marker moves. Clear the field to leave the actor's heading unspecified. Each saved shot keeps both actor headings independently.

The compiler adds a front, back or side-on cue relative to the camera's position and retains the exact heading in the saved layout and the frozen Daily production packet. Where two actors share a display name, the cue identifies their respective roles. An unspecified heading keeps the canonical older layout byte-for-byte, and a camera at the actor's position cannot define a relative cue. This is a planar authoring instruction for a later renderer.

**SOURCE_REVIEWED and RUNTIME_TESTED.** The MIT `rotTo`, `wrapA` and `toward` functions in the pinned Open Story code define the angle convention and cue boundaries. The viewport source consumes the same stored `rot` for the supplied person and prop representations. Factory adapts the planar calculation and supplies its own markers and cast. The isolated Windows probe extracted only the three pinned math declarations and matched 2,524 Factory classifications, including the limits between front, side and back. The original `app-core.js` SHA-256 is `c74a532288d30a1f1885055d783def90e6a560154a20ad4e3442faaefcdf1b39`. [Bearing and wrap](https://github.com/sirlifehacker/open-story/blob/6a0652dd21fd44cfa6d316bb759ec42f3347d527/src/app-core.js#L9) · [Relative cue](https://github.com/sirlifehacker/open-story/blob/6a0652dd21fd44cfa6d316bb759ec42f3347d527/src/app-core.js#L43) · [Viewport use](https://github.com/sirlifehacker/open-story/blob/6a0652dd21fd44cfa6d316bb759ec42f3347d527/src/engine.js#L582) · [MIT notice](../../factory/backend/creative/licenses/open-story.txt)

**INTEGRATED.** Edge saved 0° and 180° for Mira and Tavi, moved an actor without losing their heading, then saved a second revision with Mira at 90°. Reopening each revision restored both arrows. The prompt changed from front to side-on for Mira. The Daily API verified that changing a later revision leaves a prepared production packet byte-for-byte identical. A two-actor layout without facing produced identical compiler output against the original #135 compiler at `8526cf0`, with frozen document digest `35b4efde8036ac3887ed6482e47fef679eca29956d387b1b4a5c3f9c3a7076f6`. Reproduce the direction comparison with Node on PATH and `PYTHONPATH` set to the repo root, then run `python tools/oss-probes/compare_stage_facing.py <pinned-app-core.js>`.

### Render a Daily edition from saved selections

1. In Daily, open **Edit a video from references**. Choose a visual per scene. A recorded narration starts at program time zero. Expand **Selected take dialogue** to add a licensed WAV and optional caption. The caption is baked into the picture for the recording's duration.
2. Render the edit. For another edition, **Restore selections from an edit** loads the previously chosen visual, camera effect, take dialogue and shared narration. Only surviving scene IDs with matching compiled direction and eligible references receive restored take settings. Changing the selected visual or camera effect clears its local recording. An operator can select another eligible visual and attach its recording. The same form creates a new take with a new camera effect or recording.
3. Send each finished edition to Review and render its approval master. Each handoff creates a separate Review item. The original item keeps its decision and artifact. The new one requires its own approval and explicit Daily binding.

Visual reuse is keyed by the actual encoder build, command including source digest, duration, filters, size, frame rate, quality, and any rendered caption and font. The renderer verifies cached bytes in the account and rechecks current rights before publishing. Position changes affect the concat order, audio offsets and final mix. Shot-local captions depend on the selected line and its duration. Program narration has an independent digest. The current Daily contract is a 15-second master.

## Measured editions

The [worker receipts, job IDs and source/segment/master hashes](TAKE_EDITION_JOBS.json) and [independent FFmpeg decode](TAKE_EDITION_DECODE.json) cover one three-scene Windows CPU run. The two cold controls used the same inputs and a fresh Daily entry with segment reads disabled. Timing covers enqueue through worker exit. Artwork preparation, speech synthesis and approval-master rendering are outside this timing.

| Edition | FFmpeg scene encodes, warm / cold | Warm / cold assembly | Other observed work |
|---|---:|---:|---|
| Select an existing alternate | 0 / 3 | 1.221 / 2.237 s | 3 verified segment reads, 0 artwork calls, 0 speech calls, 1 final mux/mix |
| Create a camera move and replace its line | 1 / 3 | 1.664 / 2.149 s | 2 verified reads, 0 artwork calls, 1 local eSpeak synthesis, 1 final mux/mix |
| Move, add, remove and retime | 2 / 3 possible | 2.003 s warm | Re-encoded the two retimed scenes. The added scene reused identical elementary picture inputs after explicit selection. |

The run initially generated four Beacon stills and two recordings. It made a separate audition that encoded the alternate once. All seven assembly jobs completed. Three separate approval-render jobs produced the original and both alternative masters with passing Review QA. Only the original was approved. This local reference-editing path made zero neural image or video provider calls on both warm and cold controls.

Decoded picture matched the saved segments in all 1,440 frames across the original, alternate, new take and reordered edition. The three original five-second ranges became 2, 8 and 5 seconds. The line and caption moved from 5 s to 2 s. The mix retained the shared narration at zero. Correlation with the separately decoded WAVs exceeded 0.99 for the measured lines and narration, including all three Review masters. The post-line caption sample returned to the background pixel count. Replay locally with the following commands. For the Beacon/speech qualification, provide an isolated Pillow install and set `FACTORY_TAKE_PROBE_ESPEAK` to an installed eSpeak NG executable. The regular regression uses generated images and PCM.

```text
python -m pytest -q tests/test_selective_takes.py --basetemp=data/take-check
python tools/oss-probes/verify_take_editions.py data/take-check/test_selective_editions0 --ffmpeg PATH_TO_FFMPEG
```

## Portfolio beyond the priority list

| Source and specific component | Documentation | Source | Isolated execution | Factory integration | Verified end result |
|---|---|---|---|---|---|
| sirlifehacker/open-story sensor fit and field of view | Read | Read | Nine upstream numerical cases | Compiler and Creative Library | Structured preview API, fixed gate and angles |
| openstory-so/openstory shot-staleness | Read | Read | Pending for its server | Design influenced Factory's own preview | Revision comparison and explicit local edit tested in Factory |
| [FXI camera moves, validate.js](https://github.com/fueledximagination/fxi-camera-moves/blob/ece76d92bd6522be1f64d07b14af0eee91a14510/src/validate.js) | Read | Read | All 43 records passed schema and semantic checks. One intentional duplicate was flagged | Candidate for card durations and aliases | Pending. Code is MIT, records/schema CC BY 4.0, example clips and previews separately restricted |
| [Three.js, PerspectiveCamera](https://github.com/mrdoob/three.js/blob/0e5031993fafa522200cfee7dc6a177009c96198/src/cameras/PerspectiveCamera.js) | Read | Read getViewBounds and getViewSize | Pending for this component | Compare with the staged frustum before adding a renderer | Pending |
| [Reanimate, capture.ts](https://github.com/NiazMorshed2007/reanimate/blob/3f7a55a2986a84ca2173e86ee9127eefe31d046d/skills/reanimate/scripts/capture.ts) | Read | Read virtual-clock capture, Playwright and FFmpeg boundaries | Pending | Deferred until Factory needs browser-authored motion | Pending |
| [GSAP, GSCache](https://github.com/greensock/GSAP/blob/5e6c35ff8eedea12d4f229129def635277d8b0f2/src/gsap-core.js#L1115) | Read | Read target-local accessor cache | Pending | Declined for persistent media caching; the component holds mutable browser target state | Pending |

Priority ranks can expand or contract. Following [native Blender qualification](EDITABLE_TIMELINE.md#desktop-editor-qualification), the register has 287 GitHub repositories, including 27 with some component runtime evidence, 18 further source reviews, 57 documentation-only and 185 refreshed historical records. Forty historical identities remain unresolved.

## Camera move duration guidance

The storyboard shows an optional duration range beside the author's shot duration. The UI reads a local projection of the two integer endpoints from [FXI Studio's data/camera-moves.json](https://github.com/fueledximagination/fxi-camera-moves/blob/ece76d92bd6522be1f64d07b14af0eee91a14510/data/camera-moves.json). The selected revision has blob `505d47da059c1efbe86b5066ef88090a94adfc2a`. All 42 selected rows match both endpoints in that blob. The remaining upstream record, `follow-ots`, specifies an over-the-shoulder composition that the generic follow-behind card does not guarantee. Unmatched cards have no FXI guidance. Existing timing and frozen card snapshots retain their original semantics.

Camera movement recipes by FXI Studio (fxi.studio), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [local projection](../../frontend/src/creative/camera-durations.json) retains the source record ID and uses Factory card IDs as lookup keys. The UI credits the publisher and links to the source and license. No remote clips or posters are loaded. The live Edge test changed between the static (4–6 s), crash zoom (2–3 s), orbit (6–10 s) and unmatched product cards. The manually entered nine-second duration survived every change.
