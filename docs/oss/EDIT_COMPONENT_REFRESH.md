# Five changed editing components

The earlier Git blob comparison flagged these five historical component paths as changed. Each review below uses the newly pinned upstream revision. Two components ran on Windows and Ubuntu WSL. The other three received source review. The inventory now records 18 repositories with current component runtime evidence, 10 with source review only, 37 with documentation only and 217 with historical evidence and refreshed metadata. The 40 unresolved historical entries remain outside the 282 confirmed repository IDs. [Inventory](OSS_COMPLETE_INVENTORY.csv)

| Component | Current finding | Factory outcome |
|---|---|---|
| OpenScene subtitle delivery | The export service prepares sidecars separately from burned titles. Its serializer selects generated or imported subtitles, orders their timestamps, checks the bounds and serializes SRT, WebVTT or ASS. | ADOPT_READY for the tested serializer. Adapted its numbered SubRip format in the standalone SLT tool. The native WAV, SRT and WebVTT now have separate receipt hashes. [Export entry](https://github.com/Theorvane/OpenScene/blob/9fb8c635c087a4dff9b846c9a67c7bfdbb5b9506/src/main/exportIpcService.ts#L345) · [Serializer](https://github.com/Theorvane/OpenScene/blob/9fb8c635c087a4dff9b846c9a67c7bfdbb5b9506/src/shared/subtitleDelivery.ts#L113) · [Retained MIT notice](../../tools/oss-probes/licenses/OpenScene-MIT.txt) |
| OpenShorts word-boundary selection | Its pure helper moves candidate boundaries toward nearby words and pads into the surrounding gap. If it cannot repair duration, it can return the proposed input. | TEST_FIRST. With a loose duration range the helper avoided every cut inside a spoken word in our corpus. Tight slot lengths need a separate validation or operator review. [Helper](https://github.com/mutonby/openshorts/blob/ef99346820be1e72b29b35e3be23406a7e9bc015/clip_selection.py#L457) · [Core license](https://github.com/mutonby/openshorts/blob/ef99346820be1e72b29b35e3be23406a7e9bc015/LICENSE) |
| SupoClip timeline | The inspected source extends sentence endings and limits padding against the next word. The current notice is SupoClip Noncommercial Source License 1.1. It reserves business evaluation and testing for written permission and describes a narrower individual-creator exception. | LICENSE_BLOCKED for reuse in the closed Factory product at this pin. The older registry license referred to earlier revisions. [Timeline](https://github.com/FujiwaraChoki/supoclip/blob/dd223a781aae1cc1970ec12ea0a2c9012c2dd1ef/backend/src/media/timeline.py#L69) · [Current notice](https://github.com/FujiwaraChoki/supoclip/blob/dd223a781aae1cc1970ec12ea0a2c9012c2dd1ef/LICENSE#L53) |
| Lumen AI Video Editor commands | The frame-based split command collects targets at the playhead and returns the IDs of right-hand clips. Motion presets merge keys within a selected range on editable visual clips. | INSPIRE_ONLY. These operations assume the upstream editable project model. Factory's versioned edit and approval contracts would need a separate adapter. [Split](https://github.com/Mas-inx/lumen-ai-video-editor/blob/a902b7f5c8c1fd681bfa697b1f2c8debfa68185b/src/editor/commands.ts#L862) · [Motion](https://github.com/Mas-inx/lumen-ai-video-editor/blob/a902b7f5c8c1fd681bfa697b1f2c8debfa68185b/src/editor/commands.ts#L1305) |
| WeftCut native export | The command forwards audio-window and per-layer source overrides to a cancellable renderer. Stream-copy mux takes explicit required-audio and staging flags. A separate conform check returns waiting media IDs. | INSPIRE_ONLY for multi-layer audio preparation. The command boundary was inspected. The underlying Rust renderer and muxer were outside this runtime trial. [Audio and mux entry points](https://github.com/WeftCut/WeftCut/blob/6b952fd71912427b1186acabee56fa60b744131c/apps/desktop/native/src/commands/export.rs#L25) |

## What the actual code returned

On each system the pinned OpenScene serializer and Factory produced byte-identical SRT and WebVTT for all 13 cues in the five original English recordings. The control deliberately shuffled input titles and added a manual title. OpenScene sorted the captions, excluded the manual title and rejected a zero-length cue. Its SRT output preserves inline markup. The Factory adaptation escapes literal markup for operator text. The 5- and 15-second Tavi sidecars also matched OpenScene on Windows, with two and six cues respectively.

The OpenShorts control supplied 46 proposed three-word windows from native RHVoice timing. Of the 92 input edges, 86 fell strictly inside a word. The margin for counting an interior edge was 0.5 ms. Windows and Ubuntu returned the same counts.

| Allowed clip length | Returned edges inside words | Returned spans outside length bounds | Returned the original window |
|---|---:|---:|---:|
| 0.1–15 seconds | 0 | 0 | 0 |
| 1.0–1.2 seconds | 51 | 16 | 18 |
| Upstream default of 15–60 seconds | 86 | 46 | 46 |

All five source recordings are shorter than the upstream default minimum. That row exercises its fallback. The mixed results in 1.0–1.2-second slots apply to the supplied window proposals and native word events. The control ran the original Python helper without a model or cloud call.

Use the [SLT instructions](RHVOICE_SLT_TRIAL.md) to create the five recordings with the current tool. Place the pinned OpenScene files `subtitleDelivery.ts`, `captionStyle.ts`, `timelineValidationPrimitives.ts` and `titleTypography.ts` from `src/shared` in one directory. Keep a copy of each upstream license with its separately provisioned source. Both probes verify Git blob IDs before running the code.

```text
node tools/oss-probes/compare_spoken_sidecars.mjs OPENSCENE_SOURCE_DIRECTORY SLT_CORPUS
python tools/oss-probes/compare_spoken_boundaries.py PINNED_OPENSHORTS/clip_selection.py SLT_CORPUS/receipt.json
python tools/oss-probes/check_portfolio_snapshot.py docs/oss/OSS_COMPLETE_INVENTORY.csv docs/oss/OSS_UPSTREAM_SNAPSHOT_20261203.csv
```
