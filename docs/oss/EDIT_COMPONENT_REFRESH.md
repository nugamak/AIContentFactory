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

## Extract a phrase with exact duration limits

The standalone Factory tool adapts the MIT core helper's handling of silence around the selected words. The operator supplies inclusive, one-based word numbers. Factory reads the native word callbacks, checks that the WAV and timing receipt match, and keeps the selected speech samples intact. It can extend into the available surrounding silence up to 350 ms before and 450 ms after. If the selected phrase cannot meet the limits, the command returns an error before writing a take. The output includes a PCM WAV, rebased native word events, SRT and WebVTT. [Upstream helper](https://github.com/mutonby/openshorts/blob/ef99346820be1e72b29b35e3be23406a7e9bc015/clip_selection.py#L457) · [Retained notice](../../tools/oss-probes/licenses/OpenShorts-NOTICE.txt) · [MIT terms](../../tools/oss-probes/licenses/OpenShorts-MIT.txt)

The five SLT recordings supplied 46 consecutive three-word selections. All 46 fit the 0.1–15-second interval. Of the 46 proposals for a 1.0–1.2-second slot, 14 contained the exact three words within the requested bounds, and 32 reported infeasible. None fit the upstream 15–60-second default. Windows and Ubuntu agreed on all counts. The two measurements use different operator intents. The upstream table measures snapping approximate times. The Factory command holds the selected words fixed.

For the original long Tavi take, words 8 through 17 read “Watch my right eye as I wink and keep speaking.” Both systems selected samples 48,900 to 117,300 (exclusive) at 24 kHz. They produced identical WAV (`aae0093dd7c429a990583f565dd70cfa75d089f17894d251a183077a3c848c4c`), SRT and WebVTT. The Windows screening MP4 contains 85 H.264 frames and 2.85 seconds of AAC. Its two caption texts and timestamps survived extraction from the MP4. Decoded audio aligned at zero sample lag (correlation 0.996844), and the screen-right eye closed on frames 45–48 while the opposite eye stayed open. The MP4 SHA-256 is `5755c3c27d29aaea020feee026a7691f9b04ca673f617042778abe858e9f7bf8`.

```text
python tools/oss-probes/slt_excerpt.py FULL_TAVI_SLT_TAKE line EXCERPT --first-word 8 --last-word 17 --min-ms 2800 --max-ms 2850
ffmpeg -ss 2.0375 -i TAVI_FULL.mp4 -i EXCERPT/line.wav -i EXCERPT/line.srt -map 0:v:0 -map 1:a:0 -map 2:s:0 -t 2.85 -c:v libx264 -crf 18 -c:a aac -ar 48000 -b:a 128k -c:s mov_text -metadata:s:s:0 language=eng -movflags +faststart selected-words.mp4
```

## Reproduce the upstream controls

Use the [SLT instructions](RHVOICE_SLT_TRIAL.md) to create the five recordings with the current tool. Place the pinned OpenScene files `subtitleDelivery.ts`, `captionStyle.ts`, `timelineValidationPrimitives.ts` and `titleTypography.ts` from `src/shared` in one directory. Keep a copy of each upstream license with its separately provisioned source. Both probes verify Git blob IDs before running the code.

```text
node tools/oss-probes/compare_spoken_sidecars.mjs OPENSCENE_SOURCE_DIRECTORY SLT_CORPUS
python tools/oss-probes/compare_spoken_boundaries.py PINNED_OPENSHORTS/clip_selection.py SLT_CORPUS/receipt.json
python tools/oss-probes/check_portfolio_snapshot.py docs/oss/OSS_COMPLETE_INVENTORY.csv docs/oss/OSS_UPSTREAM_SNAPSHOT_20261203.csv
```
