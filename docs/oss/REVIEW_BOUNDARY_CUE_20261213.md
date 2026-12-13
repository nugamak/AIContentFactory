# Cue ambiguous transcript times in Review

Open a saved cut or its draft in Review. A zero-duration boundary offers an action for the relevant opening or ending. A long word warning offers an action for its source start. The action uses the immutable S1 preview and positions the player 0.5 seconds before the flagged time, clamped to the available beginning. It leaves the player paused for inspection. Keyboard focus moves to the existing playback control. A warning outside that preview keeps its text and does not offer a misleading jump.

Saving, rendering and approval keep their existing controls and identities. The jump neither applies a new timing rule nor changes the selected words. If the current player shows a Review master, the action switches to the original suggestion. It never satisfies the master-played requirement. The preview and draft may describe different source intervals, so the seek uses the original S1 source start rather than a draft offset or the master's compacted clock.

The [AutoSubs and Factory comparison](DIALOGUE_CUT_EDGES_20261212.md) ran the exact WASI timing module at `79e73295193cc04046c6cc13c5418e296d6777fe`. It supplied the audition use case. Factory reuses its own video and clock and ships no AutoSubs code. The comparison did not support changing the automatic cut policy. The 8-second advisory threshold remains a display rule. It is not a general estimator of loss.

## Windows evidence

A built Factory UI ran in Edge against an isolated SQLite project. A generated 160 × 90 MP4 and an authored control transcript were supplied to the Factory test harness. The real saved edit and CPU queue produced the current FFmpeg approval master. The suggestion preview used an actual MP4 served by Factory's media/range endpoint. Its synthetic cut bounds and transcript facts isolate the requested behavior without running another speech model or using private recordings.

| Selected warning | Warning on SOURCE clock | Start of S1 on SOURCE clock | Expected / actual player time |
| --- | ---: | ---: | ---: |
| Saved opening, from selected master | 44.691 s | 43.141 s | 1.050 / 1.050 s |
| Draft ending | 46.791 s | 43.141 s | 3.150 / 3.150 s |
| Draft ending after reload | 46.791 s | 43.141 s | 3.150 / 3.150 s |

The browser observed no write methods during the jumps. Edit data, history, render state and master bytes matched before and after the operations. The master SHA-256 was `032be8a2eb277efdaa2b8b369eafc9e3a643e3c57d18a11d9d5f78c9c9248c40`. The source preview SHA-256 was `7447f703f77563e5d8a1a38390f4412cc951a28d09db0710fcbb16bc5d7015b0`. The preview returned HTTP 206 for the selected byte range. The existing RU/EN browser test also checks the long-word action, the exact end of the preview, the missing action outside it and both desktop and mobile layouts.

For automated reproduction, start the usual Factory test server and run `e2e/review-boundaries.spec.ts` and `e2e/review-master-selection.spec.ts`. For a live check, open any isolated completed suggestion with source media and a flagged timed word. Select its master first, use a warning action and confirm the source player time, the saved version and the same master identity after reload.

## Adjacent adoption check

The next shortlisted ArcReel opportunity overlaps current Factory behavior. `DailyComfyTake` already displays the saved ComfyUI prompt ID and the situation after an ambiguous submit. `test_daily_comfy.py` already asserts a single submission, recovery on a replacement lease and attachment to the exact original scene using mocked provider responses. A second implementation would not improve the documented workflow. Reopen this item for a specific observed recovery failure with the available Windows runtime. The existing Purffle path already has bilingual stereo and join checks. A separate manually labelled overlapping-dialogue recording is needed to choose a new incremental change there.
