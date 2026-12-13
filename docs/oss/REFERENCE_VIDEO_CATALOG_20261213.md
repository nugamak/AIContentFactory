# Reference video and catalog qualification

December 13, 2026. Factory baseline `27816853d12e24ccfff78d7cbefbfc66ed7b4853`.

## Exact sources and scope

- [GPT-code-video-skills at ef323efe68a14e215307f067cc45782fcab9a279](https://github.com/zhenbai123/GPT-code-video-skills/tree/ef323efe68a14e215307f067cc45782fcab9a279), GitHub ID 1493660300. The upstream default branch matched the owner's pin. `058a012` introduces the local probe, `392e4dd` adds the workflow and the next two commits edit documentation. The isolated copy stayed outside all skill directories. Reviewed [catalog](https://github.com/zhenbai123/GPT-code-video-skills/blob/ef323efe68a14e215307f067cc45782fcab9a279/resources/skills_catalog.json) and [reverse_video_probe.py](https://github.com/zhenbai123/GPT-code-video-skills/blob/ef323efe68a14e215307f067cc45782fcab9a279/scripts/reverse_video_probe.py) with particular attention to `run_cmd`, `probe_media`, `detect_cuts`, overview and strip extraction, and `write_videomd`. Code at the root is MIT. The [NOTICE](https://github.com/zhenbai123/GPT-code-video-skills/blob/ef323efe68a14e215307f067cc45782fcab9a279/NOTICE) attributes the reverse-video methodology, design and named reference files to Apache-2.0 rea-video and separately identifies the catalog sources. Treat individual candidates, demos, media and weights under their own terms.
- [JuneYaooo/rea-video at 79840bd201216ffa040a9ac93d4eaf1a0cda0266](https://github.com/JuneYaooo/rea-video/tree/79840bd201216ffa040a9ac93d4eaf1a0cda0266), GitHub ID 1438661890, already in the inventory. Reviewed [media.py](https://github.com/JuneYaooo/rea-video/blob/79840bd201216ffa040a9ac93d4eaf1a0cda0266/rea_video/media.py), [shots.py](https://github.com/JuneYaooo/rea-video/blob/79840bd201216ffa040a9ac93d4eaf1a0cda0266/rea_video/shots.py), `transitions.py` and the [Apache-2.0 license](https://github.com/JuneYaooo/rea-video/blob/79840bd201216ffa040a9ac93d4eaf1a0cda0266/LICENSE). The bounded run imports `video_info`, `build_track`, `detect_shots` and `extract_frames` using FFmpeg 9.0.2, NumPy 2.1.2 and OpenCV 5.0.0 already present on Windows. The full CLI and its optional model, ASR and downloading stages were outside the trial.
- The Factory prototype uses the idea of representative source frames and separable visual annotations. It reuses Factory's managed FFmpeg, scene detector and validated plan contract. No upstream code, catalog text, weights, demo media or fonts were copied into the product.

## Catalog crosswalk and shortlist

The pinned catalog contains 662 rows and 662 pairs after normalizing repository spelling and keeping the case-sensitive skill path as a separate field. Twelve rows map to twelve existing Factory GitHub IDs through recorded names and aliases. The bounded REST check confirmed identity for selected rows and verified that `calesthio/OpenMontage` and `OpenMontageInc/OpenMontage` resolve to GitHub ID 1195360525. Existing portfolio evidence wins. Most unmatched spellings remain unqualified. The only path-specific row in this catalog is `EverMind-AI/Raven/skills/git-story-film` (ID 1245465729 and path present at `84816807e95d9d473c83f0ab9ff48a3e1bd75265)). It would represent that skill, with its nested engine notice, independently from other Raven components. Git-film generation has no near-term Factory acceptance target. No external safety grade, test result or performance label was imported.

| Candidate | Exact inspected component and terms | Factory gap and next gate |
|---|---|---|
| explainroo, GitHub ID 1387743071 | [engine/captions.js](https://github.com/vincentsch/explainroo/blob/5dbd3af80c278d3646afd0da0a4e524032cf52d8/engine/captions.js), `buildPhrases`, `balancePhrases`, and [phrase tests](https://github.com/vincentsch/explainroo/blob/5dbd3af80c278d3646afd0da0a4e524032cf52d8/test/caption-phrases.test.js). MIT code; separate font notices and third-party assets. | TEST_FIRST. Factory already has aligned words and captions. Try pure phrase grouping for sparse last lines while retaining original word times. The special language rules are for Japanese and Chinese; measure Russian and English separately. Node/CPU for this isolated test. |
| agent-storyboard, GitHub ID 1277561099 | [manage-storyboard-projects](https://github.com/Yuuhann1999/agent-storyboard/blob/c7cfc543916c738448cb0461e378192477b4daa6/plugins/agent-storyboard/skills/manage-storyboard-projects/SKILL.md) and [process-storyboard-tasks](https://github.com/Yuuhann1999/agent-storyboard/blob/c7cfc543916c738448cb0461e378192477b4daa6/plugins/agent-storyboard/skills/process-storyboard-tasks/SKILL.md), MIT root. Read the source instructions/contracts without activating the skill. | TEST_FIRST. Show scene timing as provisional until alignment exists, and carry the selected scene binding on a returned asset. Factory already has immutable plans and return receipts. Treat these as authoring and validation ideas within Factory. External media, models and plugins are outside this test. |
| ecommerce-video-skills, GitHub ID 1276486813 | [product-demo-video/SKILL.md](https://github.com/iart-ai/ecommerce-video-skills/blob/18bdc66e5bceb440dfeb48a933de5bce1bb33312/skills/product-demo-video/SKILL.md) and [screenshot-demo.md](https://github.com/iart-ai/ecommerce-video-skills/blob/18bdc66e5bceb440dfeb48a933de5bce1bb33312/skills/product-demo-video/references/screenshot-demo.md), MIT root; clear each new screenshot and external resource. | TEST_FIRST. Save an uploaded screenshot and optional focus point per product-demo step, with an editable hold duration. Factory already binds visual references by scene. Qualify the data shape with owned stills and current FFmpeg. The example's Playwright capture and Remotion render were not run. |

`noamdorr/saas-product-demo-video` (1229929214, `c93c00ff44a65eea25ac1bb773a4565c68893ff9`, MIT root) was screened via its named skill and scaffold beat JSON. It overlaps the screenshot demo candidate and its example expects a separate Remotion composition. No shortlist slot or runtime designation. None of the shortlisted components has been run or integrated.

## Native Windows results

The owned fixture has four unique grayscale shots, zero audio streams, and a per-frame pixel barcode. Both filenames and their parent directory contain Cyrillic and spaces. Both have 120 decoded frames; the 24000/1001 CFR file is 5.005 s and the VFR variant is 5.505 s. The expected zero-based starts are 0, 27, 58, 87. The last exclusive frame is 120.

| Test | CFR | VFR |
|---|---|---|
| Decode-time starts in seconds after the first shot | 1.126125 / 2.419083 / 3.628625 | 1.126125 / 2.585917 / 3.962292 |
| Catalog manifest boundaries | 1.126 / 2.419 / 3.629 | 1.126 / 2.586 / 3.962 |
| Catalog VIDEO.md frame starts | 0 / 27 / 58 / 87 | 0 / 25 / 56 / 86 |
| Rea detector and Factory prototype frame starts | 0 / 27 / 58 / 87 | 0 / 27 / 58 / 87 |
| Exact representative pixels verified by frame barcode | 12 | 12 |

Both catalog runs wrote four JPG strips, an overview JPG, `shots_manifest.json` and `VIDEO.md`. The latter retained pending visual review. The strip images were inside each shot, with the original's intentional offsets from the boundaries. The script rounds times to milliseconds and converts them to frame estimates with average FPS, which accounts for the VFR discrepancies. The timestamps, cuts and pictured frames are measurable. Descriptions of provenance, intent and prompts remain hypotheses requiring review. An original prompt cannot be recovered from these measurements.

[Machine-readable measurements](REFERENCE_VIDEO_CATALOG_RESULTS.json) retain the complete control comparison and measured process failures.

**Failures.** A corrupt MP4 exited nonzero without a catalog manifest. Replacing the detection and storyboard filters with a missing filter triggered two real child process failures. The catalog still returned success and wrote a one-scene manifest, with no storyboard. Its runner lacks a timeout. Rea gave the correct VFR ordinals and raised on the corrupt extraction, but a requested frame 999 returned a copy of frame 119. Its `frame_times` helper has a timeout and falls back when packet timestamps do not fit; its frame extraction and streaming loops have no complete deadline. Factory's supervised timeout on a controlled eight-second child returned `TIMEOUT_RC` after 0.438 s with a 0.4 s deadline.

## Prototype and acceptance

Decision **ADAPT** the evidence workflow. Keep the existing detector and process management. [The bounded Factory probe](../../tools/oss-probes/reference_video_draft.py) requires a new output directory. It supports short local clips and silent video, resolves each measured cut to one presentation frame and selects first/mid/last by decoded ordinal. The sidecar keeps source hash, time base, original frame PTS, relative microseconds, frames and stable shot identity. The draft uses whole-second suggested durations and clearly provisional action, camera, light and style text. Measured boundaries stay in the sidecar separately from those authoring defaults. Bundles are emitted only after all selected images are present. The general ingest path still requires audio; this stand-alone evidence tool does not alter it.

The [addressed acceptance](../../tests/acceptance_reference_video_draft.py) generates both controlled clips, checks scene bounds and all 24 frame PTS/barcodes, rejects a corrupt fixture without exposing a bundle, and exercises the existing Creative Library preview/save/edit API. The same scene ID is preserved in version 2 and version 1 stays readable and byte-equivalent at the JSON contract level. The prototype stops at the API boundary. There is no reference-analysis browser entry point, queue worker, rights grant, automatic asset association, generation or Review master in this change.

The Windows command below passed the acceptance and ten existing Creative Library tests. Run it from the repository root with its locked development environment provisioned.

```powershell
$env:FACTORY_FFMPEG_DIR = 'C:/path/to/ffmpeg-bin'
$env:PYTHONPATH = (Get-Location).Path
uv run --frozen --no-sync pytest -q tests/acceptance_reference_video_draft.py tests/test_creative_library.py
uv run --frozen --no-sync python tools/oss-probes/reference_video_draft.py --help
```

The next product gate is one user-owned upload from Creative Library, using the existing account-scoped reference grant, managed queue and artifact store. Show control images and invite an explicit choice of scene boundaries before opening an editable version in the existing ShotPlan editor. Keep the longer-clip and difficult-transition detector comparison separate. The three catalog candidates can proceed independently on their own fixtures.
