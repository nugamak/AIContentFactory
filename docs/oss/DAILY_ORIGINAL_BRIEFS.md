# Daily original briefs · Windows handoff

The [starter](../../frontend/src/creative/OriginalBrief.tsx) creates a normal editable board. This is separate from the [five-shot experiment in #286](https://github.com/nugamak/AIContentFactory/pull/286). Its 3 s shots were ineligible for local Wan. The three 5 s shots here fit the existing Daily path for both stills and returned takes. Page2Video informed the use of timed sections. The scripts and test art are original. No third-party code, prompts, runtime, models or artwork are bundled.

## Reproduce

1. On a test account, save a fictional character with a single owned, non-animated prop PNG, no people, rights evidence and no exclusions. This run used a 576 × 1024 drawing of an open blue cup with an orange handle on the right, and an existing local Denis voice. Do not select a real seller or program.
2. In Creative Library open a new storyboard. Choose Sponsor / own product, Daily Original Creator or VK/Ozon Affiliate Short under Workflow template. Choose the saved card, its explicit prop and an opening. Describe the subject in the goal. Draft three shots. Edit the script, verify the framing and freeze a version. The starter saves no schedule and dispatches no job. Normal plan editing remains available.
3. Assign the saved revision to a free day once. For the control, choose the source PNG in all three shots and manually enable the second shot's 2D push-in. Generate the three saved lines with the existing local Piper control, use each recording in its scene, supply rights evidence and set matching captions. Add a separately cleared top-center PNG on [6, 9) seconds for the sponsor and mock affiliate cases. Leave it off for the creator. Confirm the local edit, assemble, send the entire edit to Review, render and play the current master.
4. To compare in an already provisioned local cycle, assign the same sponsor revision to another day. Request one Wan detail take per scene with the same prop. Inspect all three returned takes before choosing them. Reuse the same WAVs, captions and banner. Exercise the existing whole-episode path to Review on the local test fixture only. Do not approve the master.
5. For a revision check, change one creator line, save v2, assign a separate slot, reuse lines 1 and 3 and synthesize only line 2. Open both Review items again. Verify the selected player URL, artifact ID, ETag and SHA-256 of each download. Check the original file is unchanged.

## Measurements on 2026-12-17

Windows source runtime on backend [1376d9a](https://github.com/nugamak/AIContentFactory/tree/1376d9a028383cf7b13d59890e82012712517e2f), a private temporary desktop profile and supervisor. Edge on loopback, Python 3.11.14, FFmpeg 9.0.2, [pinned ComfyUI and weights](../../factory/local_cycle.py), local Piper Denis. No packaged installer test. The sponsor run preceded a form layout refinement and warning. After restart the other runs used the refined UI. The final default creator copy replaces an unsupported texture claim with an open question. The versioned example below has a manual script edit. The final copy is covered by the [browser test](../../frontend/e2e/original-brief.spec.ts).

| Case | Assembly / master job seconds | Review download SHA-256 |
| --- | ---: | --- |
| Sponsor PNG | 5.200 / 27.284 | `57d9bf7345ca6093940c5d96c2354be38ae2e3617168f3800a9b01e2eaaf77f4` |
| Sponsor Wan | 2.859 / 22.918 | `5f170b006e3eb75f5e5a62be76877443843e09e239fe1519fc3f8fa2df3302e7` |
| Creator v1 | 4.343 / 24.431 | `b352676e6ddfc776cdf4dd1d1e4352548e61f3a4e80d1eb0325aba9b11dd79b8` |
| Creator v2 | 1.800 / 24.812 | `49f2d23de643cac829df412ef0ebbad465844234cca885c217557974475d64e6` |
| Affiliate mock | 3.549 / 23.453 | `d0c479cb0655479c133b29347fd2a1f5105823f84cf091c6a722f037ab066d65` |

- Five distinct Review artifacts. Four plan hashes. The sponsor pair shares plan `b15fd82a5d1cca72ffafdf4e10ba43f7c353db716080ae1d0ca5fcd1bf81581d`. The control and three other still edits use prop `010303b8c284f5b34b644ffd7324f315c719ddb818abed4862a6592e946eee39`. Matched scene IDs, input hashes and line text against the assembly receipts. All 14 queued jobs completed in one attempt each. Three short test waits for the render status timed out during processing. We followed the original item and job IDs to completion with no render resubmission.
- Each assembly is 480 × 854 at 24 fps. Each master has 450 H.264 frames at 1080 × 1920 and 30 fps plus one stereo AAC stream at 48 kHz. Both streams start at zero and span 15 s. The sponsor pair matches across 705 audio packets including PTS, DTS, duration, size and payload hashes, and in decoded PCM. For each of the 15 line placements, mono 22,050 Hz normalized cross-correlation with the input WAV within ±200 ms peaked at the intended sample at 0, 5 or 10 s (minimum 0.993). This measures alignment. Listening quality needs a human.
- After scaling each frame to 288 × 512, the banner background at x=64..83, y=46..61 (mean R−B > 90 and G < 205) appeared on frames 180–269 inclusive in the three labeled masters and on zero frames in both creator edits. Inspected pictures and captions at frames 30, 186 and 325. For creator v2, only line 2 changed. One dialogue request is logged for v2. Both unchanged WAV hashes match v1. The orange handle's right margin shrinks from 34 to 6 pixels during the push-in and returns to 34 on frame 300, consistent with the rewritten observation.
- Local Wan returned 25 frames per shot at 288 × 512 and 5 fps. GPU job wall times were 250.862, 201.120 and 197.396 s, separate from assembly and master jobs. Whole-device use peaked at 3,635 MiB across 305 samples at roughly two-second intervals on a 6 GiB RTX 3060 Laptop. These samples can miss spikes.
- **Hold the Wan example for product use.** Shot 1 loses the visible opening. Shot 2 adds a spout. Shot 3 looks closer but proportions change. At frames 150, 225 and 299, the blue silhouette spans 150, 167 and 188 columns in the PNG version versus 152, 152 and 152 with Wan. This fixture uses at least five blue pixels per column between rows 100 and 399, B−R > 45 and B−G > 20. This is a local motion check on one drawing. Use the original PNG for an accurate demonstration. Compare every generated take to the source before use.

## Checks and boundaries

Run `npm run build` inside `frontend`. Against the usual isolated web fixture, run `npx --no-install playwright test e2e/original-brief.spec.ts e2e/creative-library.spec.ts e2e/comfy-shot.spec.ts`. Nine passed locally. Coverage includes excluded props, clearing a stale choice, narrow layout, frozen revision recovery, and no Daily POST from drafting.

No external account or publication. This creates drafts. The user must verify claims, sponsor scope, artwork, any offer and destination, AI eligibility and required disclosure. VK AdBlogger product attachment remains separate from VK upload. No sale, payout, automatic compliance, or final human approval is implied.
