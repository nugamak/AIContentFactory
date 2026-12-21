# Saved offsets and playback checks · 2026-12-21

Follow-up to [#333](https://github.com/nugamak/AIContentFactory/pull/333) at `43b996b8d7cfe43991ae9bd887bcab9e0375513a`. Keep the [earlier measurements](https://github.com/nugamak/AIContentFactory/pull/333#issuecomment-7912023663). They compared different positions. This test holds the active rectangle fixed. [Source controls, rights and earlier reproduction](ACTIVE_PICTURE.md).

## Geometry

The [measurements and individual plays](ACTIVE_PICTURE_PLAYBACK.json) are local evidence. The [Daily scene graph](../../factory/backend/creative/reference_cut.py) fits a new take, then centres it. For the 480×200 plate the old 480×854 canvas placed it at y=326. Its saved half-open interval [326,526) projected onto 1920 lines, rounding each edge, is **[733,1183)**. A fresh 1080×450 fit centres at 735, which 4:2:0 pad rounds down to **734**. Passing 733 directly to the same pad gives **732**. The mismatch already exists in synthetic FFmpeg frames before encoding.

[Offline tool](../../tools/oss-probes/active_picture.py) · [tests](../../tests/test_oss_active_picture.py). Only pass a known, clean full-width 480 px plate and its explicit rectangle on that canvas. Keep full vertical chroma resolution during odd placement, then area-sample to 4:2:0. A red control had Y=16 immediately outside and Y=81 inside. Default chroma reduction overshot V to 246. Area reduction gave 128, 184, 240 across the transition. A single shared chroma sample at an odd boundary is intentional. Both even boundaries use the original 4:2:0 grid. No inference from black pixels, user-supplied commands, changes to integer 2×/4× or changes to released recipes.

## Installed Windows test

Used the existing #332 CPU kit from `8670412b64c8e27cbc40ecdebce616ea4ab34ee0` with its bundled FFmpeg 9.0.2. Same isolated profile and eight old outputs as [the previous run](https://github.com/nugamak/AIContentFactory/pull/333#issuecomment-7912023663). For local reproduction use the same Blue Sky and Tractor (Taurus Media Technik, CC0) paired inputs from that run. Replace only the second input, the local technical extract [30,35) s from Tears of Steel © Blender Foundation 2012, mango.blender.org, CC BY 3.0. No footage distributed.

1. Use the existing 480×200, 120-frame take `5ca859e913ebd524267416d5cdde33cb5eb76c35f601dddf86cb84f74d6364f4`. Apply `anchored_1080_filter(Layout(480, 200, 0, 326))` before any caption. Encode it once with libx264 medium, CRF 12, 2 threads, BT.709 limited yuv420p, passthrough timestamps, no audio. The resulting 1,915,890 bytes fit the reference cap. SHA-256 `646d3870c6912ccddba92edfd9ba7460ab86dcdf799f185c4f3fad4d04ace1fe`.
2. Create a separate 1080p Daily plan via the installed loopback API with the three five-second shots, stereo markers and unchanged RU/EN captions. Use the ordinary supervisor and request the exact edit's Review render. The helper prepared a local input **outside** Factory. The installed binary was unchanged.
3. At 30 fps compare master frames [150,300) to the same HD reference at y=733 using the inner eight rows on each side and [the #333 method](../../tests/active_picture_metrics.py). Check the largest upward luma step between rows 730 and 737 on each frame. Verify PTS, packet digests, decoded frames, saved versions and account scope.

| Master | Actual top | Edge MSE Y at 733 | Active SSIM Y at 733 |
|---|---:|---:|---:|
| Scaled old canvas | 733 | 304.0599 | .937991 |
| New automatic centring | 734 | 1390.8664 | .896986 |
| Explicit projected rectangle | 733 | 32.5212 | .946892 |

The projection won 150/150 fixed-coordinate comparisons against both controls. Detected y=733 on all 120 Daily and 150 Review frames of the insert. At its own location y=734 the centred variant scored 27.3671 and .947520. The new path includes a preparation encode and trades a small reduction in aligned fidelity for correct placement. It does not establish a general quality or speed gain.

Daily SHA-256 `4812057a5a570c2d6bacbee84a3ee9325e219f2deb5f32da05ce7784af9b3bdb`. Review `d71d68a9e1f95da44cf81900878939b8ae50e10c5cdc85bb148a522709b66f5d`. The Daily receipt recorded reuse / encode / reuse with matching segment hashes and the prior job for both neighbours. All 240 neighbouring Daily frames matched. Replaying the captured FIT_BLUR graph up to raw frames matched all 150 frames in scene one. The final whole-master encode changed 33 of those 150 frames (mean absolute luma difference .04585 over the scene, max individual difference 28). Scene three retained 150/150 identical decoded frames. Do not promise bit-exact neighbours after whole-master encoding.

450 video PTS at n/30. One stereo track, same 705 AAC payloads and timing, same decoded mono digest. Masks at Y>120 in the lower caption area matched all 120 caption frames. Nine exact masters re-read, cross-account 404 on the new master. 18 unique jobs completed once, the previous 16 records were unchanged, no approvals. No speech or human preference trial.

## Edge presentation

[Review component](../../frontend/src/review/MasterPlaybackCheck.tsx) · [deterministic UI fixture](../../frontend/e2e/review-playback.spec.ts). A supported browser can report presentation drops even with complete files. Compare the counter at end to the value at play or completed seek. A positive delta offers an explicit replay of the same selected resource at half speed. Restore the earlier rate on completion, failure or request. No automatic replay, edit, approval, provider request or alternate artifact.

Playwright with isolated headless Edge 159.0.4402.72 on Windows, muted, 1440×1010. Check hash and media URL, record `getVideoPlaybackQuality()`, waiting/stalled events and rate. Keep callback observations separate from the browser counter. Use the **increment** for a replay of an already ended video.

| Test | Plays | Dropped frames | Plays with drops |
|---|---:|---:|---:|
| Local file, D3D11VideoDecoder, 1× | 6 | 25 | 6 |
| Same order, isolated software decode, 1× | 6 | 45 | 5 |
| Four local pairs, 1× | 4 | 9 | 3 |
| Same pairs, 0.5× | 4 | 0 | 0 |
| Unmodified installed Review, 1× | 9 | 11 | 3 |
| Source UI against installed service, 1× | 12 | 13 | 5 |
| Actual button replays, 0.5× | 4 | 0 | 0 |

Local sequence was wide720, wide1080, canvas, picture, std720, wide720. The paired test used wide720, canvas, wide1080 and picture, alternating which rate played first. The installed test used all eight previous MP4s and the new one. For the changed UI, Playwright served only the branch's compiled index and assets to its own page. GETs for the local data and actual video still went to the installed service. The new UI is not installed. All nine masters were exercised, with three additional passes. The corrected file completed both normal-speed checks with zero drops.

Four of the five warnings were followed by button replays (wide720, std1080, picture, std720). Each added 450 frames, zero new reported drops, and restored 1×. The fifth (wide1080) was checked separately at 1× and then had zero drops too. No waiting or stalled events during the measured playback windows. Drops also occurred with the whole local file buffered. A missing encoded frame, HTTP starvation or a defective GPU driver cannot be inferred. CPU load varied and some plays overlapped rendering or verification. Exact scheduling causes remain unresolved. The retry helps review a file and cannot guarantee smooth 1× playback.

## Integrator

Keep the tool opt-in. Preserve source rectangle, SAR, colour and layer provenance before considering any production render change. Verify the Review change in the next installed build on a foreground device. Test pause, seek, artifact replacement, rate restoration and a browser without counters. Keep the existing approval rule. No new dependencies, downloaded weights, external media sharing or system configuration changes.
