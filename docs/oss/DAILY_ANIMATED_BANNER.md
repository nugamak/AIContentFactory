# Saved Daily partner banner motion

Daily can save one optional **Slide and fade** effect on an existing partner PNG. Open **Edit a video from references**, select a saved edit, attach the owned PNG and set its interval and width. Enable **Slide and fade** and render the selected cut. Reopen the result from **Restore selections from an edit**. **Play the completed edit**, **Download video** and **Send whole video to Review** all address the selected job. **Undo layer changes** restores the selections from before the local edit. Earlier saved cuts and Review decisions remain addressable by their original IDs. Whole Review runs its normal master render and requires a decision for that exact output.

## Version and frame contract

The saved assembly binds the existing scene/take choices, the PNG digest and rights grant, the caption settings, the banner width and the integer content interval to `slide-fade-v1`. Any label, line break and font in the banner is rasterized into that PNG before upload and retained by digest. Captions keep their existing pinned Inter face. An unset motion keeps the previous static rendering and cache key.

The output clock is 24 fps with zero-based frame numbers. The receipt records the inclusive first frame and exclusive end frame. For `[4 s, 6 s)`, these are `96` and `144`. Let `p` be `(frame - first) / (end - first)` clamped to `[0, 1]`. The horizontally centered PNG moves from `H/8` toward `H/12`. Its top is `H/12 + H/24 × (1 − p)`. The opacity multiplies the PNG's existing alpha by `min(1, 4p, 4(1 − p))`. Frame 96 starts with zero alpha, frame 143 is the final partially visible frame, and frame 144 is outside the overlay. The offset uses each scene's start frame so progress is continuous across the cut.

The Windows [Anime.js/FFmpeg prototype](https://github.com/nugamak/AIContentFactory/pull/173) qualified timing and alpha on a short stand-alone composition. This change uses the existing FFmpeg `geq` and `overlay` filters for the two operations. The player decodes the rendered MP4 directly, using byte ranges through the existing account and digest checks. No frontend animation runtime or second renderer is required. [FFmpeg filter reference](https://ffmpeg.org/ffmpeg-filters.html#geq) · [HTTP byte range semantics](https://www.rfc-editor.org/rfc/rfc9110.html#name-range-requests)

## Reproduce the Windows control

Use the existing project environment and configure `FACTORY_FFMPEG_DIR` to the directory containing FFmpeg and ffprobe. The recorded Windows run used FFmpeg `9.0.2-essentials_build-www.gyan.dev`, executable SHA-256 `3256173f3f8bffd7df12227c68adf68025edb1832273a9530688a7bb1ed8edec` and Inter SHA-256 `40d692fce188e4471e2b3cba937be967878f631ad3ebbbdcd587687c7ebe0c82`.

```powershell
$env:FACTORY_REQUIRE_FFMPEG = '1'
uv run pytest -q tests/test_daily_assembly.py -k animated_banner --basetemp=data/daily-motion-proof
```

The test generates owned material locally: a three-shot, 15 s control at 480 × 480, a two-line English/Cyrillic RGBA PNG, one original speech-tone stand-in and the existing caption renderer. The output folder contains `control.mp4`, `animated.mp4`, `review-master.mp4`, `banner.png`, the two job receipts and `animation-evidence.json`. The recovery test requests cancellation through the real queue after the first successful animated FFmpeg scene, reopens the app and retries the same stored request. There is one retried completion and the original control completion. The failed job cannot be downloaded. The unchanged third scene is reused by digest. The test verifies both Whole Review records and the new artifact's ETag.

For UI regression, start the usual isolated Factory server and use `BASE_URL` and `CHROMIUM_PATH` to select it and the locally installed Chrome. From `frontend`, run `npm run typecheck`, `npm run build` and `npx playwright test e2e/daily-layer-edit.spec.ts`. The Playwright fixture exercises selecting the effect, undoing it, saving and restoring a specific job. The live control also exercised the saved player from 3.8 s through the end of the animation and decoded the downloaded MP4 in the same browser for frame comparisons.

In Windows Chrome 158, 15 forward and reverse seeks across frames `95, 96, 102, 119, 120, 132, 143, 144` and back produced identical decoded RGBA hashes between the saved player and the independently loaded download. The live exported MP4 and the inline response both had SHA-256 `a806f0c1a18d918d7f1df4b70e72226608a082f0f98b392ba6a0ad6fbdb0b824`. After **Current master** was selected, the Review player requested its exact saved artifact with ETag `e98f9a0123a188358aacf3ff5d23f9d0867c113852b02dfe022c3d53cfc3befc`. No Review decision was submitted.

## Recorded measurements

| Zero-based frame | Top calculated (px) | Effective plate opacity | Blue in control / export |
|---:|---:|---:|---:|
| 95 | 60 | 0% | 31 / 31 |
| 96 | 60 | 0% | 31 / 31 |
| 102 | 57 | 25.1% | 31 / 86 |
| 119 | 50 | 50.2% | 31 / 142 |
| 120 | 50 | 50.2% | 62 / 159 |
| 132 | 45 | 50.2% | 62 / 159 |
| 143 | 40 | 4.2% | 62 / 71 |
| 144 | 40 | 0% | 62 / 62 |

The acceptance thresholds are ±2 px at the measured plate edge, ±12 out of 255 RGB levels at the plate interior and ±5 at the sampled positions in the surrounding image and caption area. The position and opacity assertions passed. A whole-picture luma scan found 120 pixels above 5 levels over 312 frames outside the effect and 55 above 5 outside the padded overlay rectangle `[160,320) × [32,122)` during the effect. The largest isolated difference was 18 levels. The original bitmap and caption streams share the existing lossy H.264 encode, so the control comparison allows these measured encoding residues. The inline and downloaded versions of the same encoded asset have no rasterization tolerance and must match exactly.

The control and animated exports each have one 48 kHz mono AAC track. Audio and video both run from 0 to 15.000 s, with 360 video frames. All 705 audio packets matched by payload SHA-256, timestamps, duration and priming metadata. Decoded PCM matched byte for byte with SHA-256 `e59a68cd4cc8fe0cd295d0be42c2a604948901441a19e41be941139fead5e0a7`. The test includes voiced samples at the start and the second-shot cue and quiet samples at 3 and 12 s. This check compares the Daily exports; Review identifies its own rendered artifact.

### HD color compatibility

New Daily jobs pin `rgba-bt709-limited-v1` in the internal banner contract and receipt for the untagged HD sizes used by Review. The PNG stays RGBA through scaling and optional alpha animation, then explicitly converts to limited BT.709 before overlay. The filter graph also keys the segment cache. Existing unversioned jobs retain their original conversion, as do SD jobs. Reopening a saved edition restores editing values only. A new HD request uses the new recipe and cannot inherit an old master decision.
