# Daily PNG colour continuity

A follow-up to the owned cup comparison in [#309](https://github.com/nugamak/AIContentFactory/pull/309). Independent base [8cd4adaa](https://github.com/nugamak/AIContentFactory/tree/8cd4adaa30a3e4d5923a530bd48417f342657154). No change to the generator, segment cache policy, encoder, schedule or approval system. Uses the existing FFmpeg build, original local drawing, synthetic recordings and internal test label. No new dependencies, models or distributable assets.

## Reproduce

1. In a portrait 480p Daily entry, use the same owned PNG in all three five-second shots. Select the middle push-in before binding the dialogue. Use a current PNG partner banner in seconds [6, 9). Render with the existing setting. Open the exact master in Review.
2. Restore the same choices, check **Match PNG colours across scenes for Review (BT.709)** and confirm the edit again. The only payload change is `png_color_recipe: "png-bt709/1"`. Use the normal queue and send the completed assembly to Review as a new item. Do not approve it.
3. Reopen both versions. Verify the opt-in, offer, dialogue and scene choices, old master bytes and exact new master. Repeat with no banner, no push-in, and compare the picture away from the banner and captions. The checkbox is available only for all-PNG choices when Review uses the HD fallback matrix. Reject mixed edits, video, SD and unknown versions. Leaving it off preserves the old render arguments and key. The banner has its own existing colour recipe.

## Observations

In the [#289](https://github.com/nugamak/AIContentFactory/pull/289) three-shot drawing replay the first shot supplied the untagged stream parameters for a 480 × 854 cut. Review decodes that height as limited BT.709. The two static shots decoded closer to the PNG under a 601 matrix. The banner graph in shot 2 instead produced a 709-tagged segment, including the seconds outside the graphic. Removing the banner reduced the mismatch even with zoom. Removing zoom and retaining the banner preserved the mismatch. The current [banner correction](https://github.com/nugamak/AIContentFactory/pull/176) sets the overlay's conversion. This option pins the first scale for the **underlying PNG** on every selected shot, before padding, zoom or overlay. Each changed FFmpeg argument list gets its own segment key.

The original 24 fps Daily assembly reproduced byte for byte (`3698cb860e179a8780657a65376474cbee6442b187a4c76c7bcc13a07c656ce4`). Six local factor controls included that baseline, no banner, no zoom, explicit static conversion, explicit conversion on both paths and explicit conversion without a banner. The two-path control matched the new queued assembly (`5fe16d685abec9ca1200a40d7e12c39ce2ada05d56109c684db39d88e1288c51`). All six audio timelines and packets matched. The changed banner area in the corrected pair was present on [144, 216) at 24 fps. Measured the mean absolute RGB difference in a 240 × 80 patch at (120, 52) with and without the layer under 709. Outside peak 0.60, inside minimum 37.12 on an 8-bit scale.

For this blue drawing only, use the [cup measurement](https://github.com/nugamak/AIContentFactory/blob/a51fa0e89774c8ef3916297e5fedae9a18722938/docs/oss/DAILY_PROP_COMPARISON.md) at 288 × 512. Within the central half of the body at 32–55% height, round each frame's mean RGB and take the per-scene median over 150 Review frames. Source PNG (42, 100, 213).

| Review edition | Shot 1 | Shot 2 | Shot 3 | Channel span |
| --- | --- | --- | --- | --- |
| Existing PNG edit | 32,99,216 | 40,99,211 | 32,99,216 | 8,0,5 |
| Same edit opted in | 39,98,211 | 40,99,211 | 39,98,211 | 1,1,0 |

Windows source build with local Edge and a CPU supervisor. Three encoded segments, one assembly (5.94 s) and one Review render (33.40 s). Artifact `01MA2BQG7TMB7M5A5CFPNN5DJQ`, SHA-256 `877a63a7f0fa47aaaaa2dd74a62e328c75c07afadd4cf1107df4bb3e1c6dff73`. 15 s, 450 frames, one stereo stream, 705 identical AAC packets with timing and identical decoded PCM. Seven prior master digests and 18 earlier job rows preserved. After restart both colour settings restored, five masters reopened at four positions each, no writes or HTTP failures. One Windows Proactor 10054 connection reset appeared in the local log during reopens. Cause undetermined.

The measurement checks this SDR illustration and FFmpeg path. It cannot certify exact ICC, transfer-function or perceptual agreement. No human acceptance, installed build run, platform upload or new model run. Before integration check adjacent UI changes in #304 and #309 and repeat in the packaged app. See `tests/test_daily_png_color.py` for the CPU regression cases and `frontend/e2e/daily-png-color.spec.ts` for the mocked UI transitions.
