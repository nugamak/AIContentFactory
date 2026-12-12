# Kanvis Studio and saved Daily layers

The owner supplied [Kanvis Studio](https://github.com/Kanvis-chen/kanvis-studio-3.0). The review pins revision [`39260ec80f37d3102edae323decde740605ad97a`](https://github.com/Kanvis-chen/kanvis-studio-3.0/tree/39260ec80f37d3102edae323decde740605ad97a), the observed upstream head. The root MIT license allows commercial software reuse with notice. The adapter retains the timeline's Kanvis and OpenCut attribution in [Kanvis-MIT.txt](../../frontend/public/licenses/Kanvis-MIT.txt), distributed with the UI. No upstream media, fonts, model weights, or template assets are included.

## SOURCE_REVIEWED

| File at the pinned revision | Verified behavior | Decision |
|---|---|---|
| [ArtifactTimeline.tsx](https://github.com/Kanvis-chen/kanvis-studio-3.0/blob/39260ec80f37d3102edae323decde740605ad97a/packages/ui/src/components/ArtifactTimeline.tsx) | A move preserves duration and clamps its start within the canvas. Pointer-driven drafts precede commits. Lane packing, snapping, and clips use frame positions. The waveform function produces seeded SVG decoration. | **ADAPT** the bounded move in a keyboard-accessible native range input. Daily already exposes both time endpoints and qualifies its PNG. |
| [CaptionStyleEditor.tsx](https://github.com/Kanvis-chen/kanvis-studio-3.0/blob/39260ec80f37d3102edae323decde740605ad97a/packages/ui/src/components/CaptionStyleEditor.tsx) | Selected captions combine a style preset and overrides before applying a patch. Position has named choices. | **ADAPT** the position choice through Factory's existing per-line FFmpeg overlay. |
| [artifact.ts](https://github.com/Kanvis-chen/kanvis-studio-3.0/blob/39260ec80f37d3102edae323decde740605ad97a/packages/core/src/artifact.ts) | Batch operations validate parameter, update, split, add and delete requests. A batch produces one history edit. Undo applies inverse edits in reverse order. | **ADAPT** the commit-and-undo pattern. The existing immutable assembly job stores the layer settings with the original takes. The Undo button restores the selected edition's unsaved layer settings. |
| [ai-relay.ts](https://github.com/Kanvis-chen/kanvis-studio-3.0/blob/39260ec80f37d3102edae323decde740605ad97a/packages/server/src/ai-relay.ts) | The relay parses explicit layer updates, selection, seek, split, delete, playback and history commands. Layer patches undergo edit-schema validation. The relay has its own credential configuration. | **DEFER** AI commands until Factory needs operator-confirmed structured edits through its existing provider and key store. |
| [MCP server](https://github.com/Kanvis-chen/kanvis-studio-3.0/blob/39260ec80f37d3102edae323decde740605ad97a/packages/mcp-server/src/server.ts) and [HTTP transport](https://github.com/Kanvis-chen/kanvis-studio-3.0/blob/39260ec80f37d3102edae323decde740605ad97a/packages/mcp-server/src/http.ts) | Tools reach its project and artifact stores, expose layer updates, splits and undo/redo, and start or cancel its render jobs. | **DEFER**. Any future tool would call Factory's saved-edit and queue APIs with account, rights and frozen-version checks. |

### Animation candidates

- **TEST_FIRST**, native SVG motion. [Motion SVG renderer](https://github.com/Kanvis-chen/kanvis-studio-3.0/blob/39260ec80f37d3102edae323decde740605ad97a/packages/core/src/motion-svg-renderer.ts) accepts a component ID, bounded properties and frame dimensions. The [standard catalog](https://github.com/Kanvis-chen/kanvis-studio-3.0/blob/39260ec80f37d3102edae323decde740605ad97a/packages/core/src/standard-motion-catalog.ts) is an index. Next select one component for a transparent, timestamped overlay test against FFmpeg on Windows. The runtime, asset chain and template-level render remain to qualify.
- **DEFER**, external motion-scene pack. The [adapter](https://github.com/Kanvis-chen/kanvis-studio-3.0/blob/39260ec80f37d3102edae323decde740605ad97a/packages/server/src/adu-motion-adapter.ts) locates and runs a separate Python CLI, using `py` on Windows. The [third-party notice](https://github.com/Kanvis-chen/kanvis-studio-3.0/blob/39260ec80f37d3102edae323decde740605ad97a/THIRD_PARTY_NOTICES.md) identifies MIT for the external pack at catalog version `3.14.1-rc.1`. Reopen with an exact asset manifest and a measurable gain over Factory's compositor.
- **DEFER**, Remotion projects. [remotion-intake.ts](https://github.com/Kanvis-chen/kanvis-studio-3.0/blob/39260ec80f37d3102edae323decde740605ad97a/packages/server/src/remotion-intake.ts) inspects import metadata and classifies native, hosted and rendered media inputs. Qualify runtime licensing, project code and assets for each chosen project before importing it.

## RUNTIME_TESTED

Two Kanvis batch tests ran on Windows with Node.js 24 and upstream-lock Zod 4.6.7. The local harness redirected the fixture's barrel import to the pinned `artifact.ts` leaf and ran its original assertions in Vitest 4.1.9. One test moved several edits through one revision and successfully restored and replayed the batch. The other rejected a later invalid operation without leaking a partial mutation. Runtime coverage is the core batch component. The Kanvis application, MCP, relay and animation engines have source evidence only.

## Factory integration

In Daily, open **Edit a video from references** and select a completed edition. The operator can shift a PNG without changing its duration, set its maximum width from 25 to 90 percent, and place dialogue captions at the top, middle or bottom. **Undo layer changes** restores the selected saved edition's banner and caption position while retaining the current shot and audio inputs. A rendered edition has a new assembly job identity when its settings change. The existing cache key includes the FFmpeg filter arguments. The receipt binds layer settings, the banner grant and the selected audio to the resulting artifact.

The completed-edition video preview and download use the same job ID and exact FFmpeg output. Whole Review admits that exact digest as its source and uses its normal approval render and technical checks. Each edition has independent Review decisions. The uploaded-image thumbnail is a placement guide. The rendered video is the reference for timing, stacking and export.

Banner positions are whole seconds in the existing 15-second edition. Captions are the existing burn-in dialogue layer and follow each recorded line's audio duration. Shared narration still has its own audio input. Generic multilayer timeline editing and live composition preview are separate candidates.

### Windows acceptance

The fixture uses three generated stills, a 50-percent-alpha PNG, an audible two-second PCM signal and one Cyrillic dialogue caption. The real CPU worker produced two 360-frame Daily editions at 24 fps and 15 seconds. The browser test separately exercises reopening, the 4–6 to 7–9 second move, the 60 to 30 percent width change, the bottom-to-middle caption move, Undo, and exact-job Review links.

| Check | Result |
|---|---|
| Old and new banner boundaries | Old frames `96–143` and new frames `168–215` include the banner. Adjacent frames are clean. The new banner crosses the center sample and clears the old outer-width sample. Active frames have one 50-percent-alpha overlay. |
| Caption timing | The caption appears in the requested region at 1 second and is absent after the two-second audio line. |
| Scene reuse | The first two segments encode again. The third reuses the original segment from the first job and retains the same SHA-256. |
| Daily source bytes | Preview and download are identical. Baseline SHA-256 `870871852daafee529d06d2061f9e949a14545556325a8d3e4f39f7c9843f2c7`. Revised SHA-256 `e8ce37684bdde595997c541b0226d94db5db0d4132242ab7b0b1ae330ff65f9c`. Both remain accessible by job ID after restarting the application. |
| Review master | Review admitted the saved source digest and produced an independent 1080×1920, 30 fps master with a fresh decision state. Edge followed the Daily handoff and played the exact revised master through 15 seconds against the running Factory server. The stream and its ETag match SHA-256 `14b690a68862105ce7825288c60c1c4d673249680e304205c093399e85d94755`. |
| Sound | The old and revised Daily audio decode to identical PCM, SHA-256 `848d3b422a171be011434830653253e715c1d1f7dd680426056d048a9c6c1cd9`. The two Review masters also have identical decoded PCM within that pair, SHA-256 `20907a920d8df98cdb6f82ab0065b4836d882eaf4e4e5d2c2d23af144487ca48`. |

Targeted local testing passed 27 backend tests and 2 Edge fixture tests. Two unrelated OTIO tests skipped in the local environment because the optional package was absent. The production frontend build included the source notice. The registry check classified 300 public repositories, with 46 runtime records and 32 further source-reviewed records.
