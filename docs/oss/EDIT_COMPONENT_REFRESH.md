# Five changed editing components

The earlier Git blob comparison flagged these five historical component paths as changed. Each review below uses the newly pinned upstream revision. Two components ran on Windows and Ubuntu WSL. The other three received source review. The 40 unresolved historical entries remain outside the 282 confirmed repository IDs. The [current report](OSS_FINAL_REPORT.md) includes the later source reviews. [Inventory](OSS_COMPLETE_INVENTORY.csv)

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

## Download a reviewed Tavi excerpt

The Review API exports the retained transcript and caption corrections of a saved clip version. Its shared SubRip writer is the [OpenScene adaptation](../../factory/backend/review/sidecar.py). Plain captions reuse the FFmpeg renderer's cue grouping. OpenEdit exports its clip-relative word events. The endpoint checks account, item, version, edit digest and transcript content before sending the file. [Operator instructions](../OPENEDIT_REVIEW.md#download-captions-from-a-saved-version)

For the [acceptance test](../../tests/acceptance_review_subtitles.py), supply the original 15-second screen-right Tavi master and the matching SLT word-event receipt. Set `FACTORY_TAVI_MOVIE_TAKE` and `FACTORY_TAVI_SPEECH_TAKE` to their respective directories and `FACTORY_FFMPEG_DIR` to the installed FFmpeg directory. Use a fresh output directory for each run.

```text
python -m pytest -q tests/acceptance_review_subtitles.py --basetemp=out/review-srt
```

The fixture repeats the source to satisfy the selection pipeline's 20-second minimum, seeds suggestion previews and QA, and injects one word error. The real CPU worker renders the selected interval from 2.0375 to 4.8900 seconds. The Windows master has 86 H.264 frames at 1080×1920, 30 fps, and an AAC stream of 2.8525 seconds. After restart, both versions download with caption intervals 0.130–1.030, 1.030–1.830 and 1.830–2.740 seconds. The historical middle cue reads “as I link and”. The corrected one reads “as I wink and”.

Windows and Ubuntu produced identical SRT bytes. The SHA-256 for v2 is `7aaf613ef1f4a195defa26be2191f10175e7dbda31032fc153e1e0dc4e690f96` and for v3 is `7f39c70d0995efea0fd684a5fb498f1a4bed37c4ad298ea075c8f596b28a40b6`. The Windows master is `59f12d3f6f56316ae654705a33d5d78df613cffbf771fe212057a55f75752025`. An independent offline CPU int8 decode of its audio with the installed faster-whisper small revision `536b0662742c02347bc0e980a01041f333bce120` returned all ten corrected words. The source recording is synthetic. The three files are in the workstation's `Documents/Codex/AIContentFactory-Daily-Speech-20261203` directory.

To replay the real [browser check](../../frontend/review-e2e/review-srt.spec.ts), serve the built UI on loopback with `FACTORY_DATA_DIR` set to the passing fixture's nested `data` directory. Set `REVIEW_SRT_FIXTURE` to its `review.json`, set `BASE_URL` to that server and run `npx playwright test --config=playwright.review.config.ts review-srt.spec.ts` from `frontend`. Windows Edge verified both downloaded files with a third word still unsaved in the editor.

To exercise OpenEdit with the same fixture, also set `AICF_OPENEDIT_TEST_MANIFEST` to the verified offline runtime manifest. The Ubuntu highlight render produced a master with SHA-256 `0764caf7732c33a2aacd4c5924fa38f6efa2a44a704d0050eaace6fa99760743`. Its v3 SRT has ten word cues, including “wink” at 1.438–1.738 seconds, with file SHA-256 `20d7904fd707e7c2038530f425f1b20a734a3b4e8d3ffcb0708c34aa52fc0282`.

## Reproduce the upstream controls

Use the [SLT instructions](RHVOICE_SLT_TRIAL.md) to create the five recordings with the current tool. Place the pinned OpenScene files `subtitleDelivery.ts`, `captionStyle.ts`, `timelineValidationPrimitives.ts` and `titleTypography.ts` from `src/shared` in one directory. Keep a copy of each upstream license with its separately provisioned source. Both probes verify Git blob IDs before running the code.

```text
node tools/oss-probes/compare_spoken_sidecars.mjs OPENSCENE_SOURCE_DIRECTORY SLT_CORPUS
python tools/oss-probes/compare_spoken_boundaries.py PINNED_OPENSHORTS/clip_selection.py SLT_CORPUS/receipt.json
python tools/oss-probes/check_portfolio_snapshot.py docs/oss/OSS_COMPLETE_INVENTORY.csv docs/oss/OSS_UPSTREAM_SNAPSHOT_20261203.csv docs/oss/OSS_UPSTREAM_SNAPSHOT_20261210_ADDITIONS.csv
```
