# Active picture before the matte · 2026-12-21

**Decision.** For a new vertical Daily edition made from these local horizontal takes, use the existing 1080p plan when the machine can afford it. For a future integer enlargement, scale the clean take, then reconstruct its recorded matte before drawing other layers. Do not remove black pixels from a finished master. Treat geometry and layer order as part of the frozen render key.

This follows [#330](https://github.com/nugamak/AIContentFactory/pull/330) at `20402b3816ec54a8c12219081b09b5599482c8f0` (tree `ab510678676f19fb33990d7568d1e5e0965003e8`). Main at check `8cd4adaa30a3e4d5923a530bd48417f342657154`. The [previous single-style observation](https://github.com/nugamak/AIContentFactory/pull/330#issuecomment-7908751229) is excluded from all counts below.

## One variable at a time

[Filter](../../tools/oss-probes/active_picture.py) · [metrics](../../tests/active_picture_metrics.py) · [acceptance](../../tests/acceptance_active_picture.py) · [machine record](ACTIVE_PICTURE.json).

Three five-second takes at 24 fps. Blue sky, a full-canvas portrait, then tractor. Two matched pairs use identical unpadded takes, Lanczos, square-pixel limited BT.709 yuv420p, scene boundaries, x264 veryfast CRF 23, two threads and a copied AAC track. For A, pad 480×270 at (0,292) on 480×854 and scale everything. For B, scale the plate before padding with the original offsets multiplied by the same factor. No crop detection. Both encode each shot separately. No captions in these controls.

Compare the decoded active image with the corresponding HD source at the target size on the same clock. Exclude the matte. Edge MSE is the mean squared luma error over the first and last four source rows after scaling (8 rows on each side at 2× and 16 at 4×). Inside excludes those bands. Lower MSE and higher full-picture SSIM Y are better. The 1% interior regression cap is a fixture check selected after exploration, without a perceptual interpretation.

| Scene | Scale | Edge MSE A → B | Inside MSE A → B | SSIM Y A → B | Lower edge MSE |
|---|---|---|---|---|---|
| Blue sky | 2× | 172.73 → 53.66 | 50.05 → 50.11 | .949060 → .954004 | 120/120 |
| Tractor | 2× | 103.33 → 43.63 | 36.99 → 37.04 | .913755 → .915916 | 120/120 |
| Blue sky | 4× | 196.14 → 47.87 | 53.19 → 53.21 | .931611 → .936239 | 120/120 |
| Tractor | 4× | 112.94 → 35.65 | 37.47 → 37.35 | .876657 → .880507 | 120/120 |

These are 240 distinct landscape frames evaluated twice. Interior MSE increased slightly in three rows. The result supports a boundary fix. It does not show general detail recovery, a speed gain or a model comparison. Each pair kept all 120 decoded portrait frame hashes identical, 360 sequential frame timestamps and the source's 705 AAC payloads with PTS, DTS, duration and time base. [Synthetic regression](../../tests/test_oss_active_picture.py) checks the first and last white rows with asymmetric borders. Scaling a 290/292 matte must give 580/584, even though centering again would give 582/582.

## Existing Daily route

The [plan selector](../../frontend/src/creative/CreativeLibrary.tsx) starts at 720p. [Daily](../../factory/backend/creative/reference_cut.py) already fits before padding. [Review](../../factory/backend/review/master.py) scales the assembled canvas through [framing](../../factory/backend/pipeline/framing.py). Three independently frozen plans used the same pin for each take. The new isolated filter was never injected into the application. This comparison also changes intermediate encode dimensions, sampling and text rasterization.

| Plan | Active rows of 1080×1920 output, half-open | Blue sky edge MSE / SSIM Y | Tractor edge MSE / SSIM Y |
|---|---|---|---|
| 480p | [656,1264) nominal | 586.90 / .914134 | 329.43 / .849313 |
| 720p | [654,1263) | 115.25 / .934678 | 88.38 / .882072 |
| 1080p | [656,1264) | 54.08 / .944532 | 40.68 / .898164 |

On this FFmpeg build, 720p places 720×406 at y=436. A 1.5× resize yields 609 luma rows from y=654. Extract Y before cropping. Assuming 608 rows from y=656 inflated the 720p error. The 480p matte boundary falls between samples after scaling. Compare each plan against its own aligned reference with eight-row bands and 150 frames per scene. A whole-plan change re-encodes the portrait too. Do not claim unchanged neighbours for that route.

Windows source tests used the API, isolated database, preflight, duplicate submission, actual CPU worker and FFmpeg, app reopen, exact Review artifact, account rejection and no Review decision. All three masters have 450 frames at 30 fps. The lower matte carried a RU cue on [0,2) and an EN cue on [10,12). The bright-pixel test checks visibility for 60/150 frames in each landscape shot, without assessing typography. The stereo packet digest and decoded mono samples matched across masters. Four test onsets were at 1, 6, 11 and 14 seconds. No speech claim, installed executable, live provider, release, upload or human approval.

## Reproduce

Use the existing test environment and local FFmpeg 9.0.2 with ffprobe. No new dependency. The untagged HD sources use the existing HD BT.709 limited assumption. The code checks all three source hashes before their respective decodes. Use the local files only.

- `blue.webm` and `tractor.webm` are Taurus Media Technik CC0 controls from [Blue sky](https://commons.wikimedia.org/wiki/File:Video_Codec_Test_blue_sky_1080p25.y4m.webm) and [Tractor](https://commons.wikimedia.org/wiki/File:Video_Codec_Test_tractor_1080p25.y4m.webm).
- `piper-denis-ru-master.mp4` is the Factory [test avatar](PIPER_AVATAR.md). All source sound is excluded. Fixture markers are generated locally. No media, weights or FFmpeg binaries are distributed here.

```powershell
python -m pytest -q tests/test_oss_active_picture.py tests/test_oss_motion_recipe.py
$env:KD_PLATE_FIXTURES = 'C:\local\controls'
python -m pytest -q tests/acceptance_active_picture.py
```

Use a fresh pytest temporary directory. Inspect each case's `plate.json`, MP4s, caption log and per-frame SSIM and MSE tables. The low-resolution case also emits both pairs. CI exercises geometry and the synthetic edge only when the corresponding tests run. The media acceptance requires the pinned inputs.

**Integrator.** Keep existing saved editions intact. Offer 1080p only as a new explicit plan choice. For any future plate port require validated source, SAR, matrix, range and placement before compositing. Reject unknown geometry, overlays baked into a matte and unsupported transforms. Re-test on the installed build with the target encoder before wiring a default. No new scheduler or automatic upscaler.
