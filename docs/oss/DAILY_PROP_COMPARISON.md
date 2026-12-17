# Verify a prop take against the frozen input

Baseline [8cd4adaa](https://github.com/nugamak/AIContentFactory/tree/8cd4adaa30a3e4d5923a530bd48417f342657154). The original control comes from [#289](https://github.com/nugamak/AIContentFactory/pull/289). Synthetic, locally owned PNG and demo copy only. No campaign, voice, publication or commercial approval. Existing React, Python, FFmpeg and Playwright tooling. No new runtime or third-party assets.

## Operator check

1. Open a one-off Daily edit with a completed managed Wan take for a single owned fictional prop. Restore the earlier edit or choose the returned video in its original shot.
2. Open **Compare take with source PNG**. Inspect the rim, handle, colour and silhouette from start to finish. Both originals are loaded on demand. Several panels may be open for cross-shot inspection. The video precedes assembly, captions and the banner.
3. Keep the take by closing the panel or explicitly choose **Use source PNG**. If the selected take has a line, acknowledge detaching its dialogue and caption first. Select a recording, rights basis and caption again for the replacement. Choose any still push-in before attaching the line. Shared narration is a separate layer.
4. Reconfirm edit rights, render and open the new whole item in Review. Check the exact current master. Previous takes and masters remain. This fallback trades generated object motion for faithful source geometry. It never edits Wan output, detects hallucinations automatically, approves a master or publishes.

## Evidence and scope

Replayed the three #289 takes in a disposable Windows source profile. The original drawing (`010303b8c284f5b34b644ffd7324f315c719ddb818abed4862a6592e946eee39`) was supplied to all three scenes of plan `b15fd82a5d1cca72ffafdf4e10ba43f7c353db716080ae1d0ca5fcd1bf81581d`. Neither the positive direction nor the drawing asks for a spout. Shot 2 already shows a left protrusion on its first native frame and throughout all 25 samples. Different seed, composition and action prevent attributing the cause to one of them.

For this drawing only, decode to 288 × 512 RGB. Restrict blue pixels to rows [105,370), B−R > 45 and B−G > 20. Use rows with more than eight blue pixels to locate top and bottom. Measure the leftmost column occupied on at least two rows in the top 24% relative to the median left body edge at 20–32% height. Divide by the median-edge body width. 18–20 px (13.43–14.93%) in native shot 2 vs 1 px (0.67%) in the drawing. The old middle-only repair retains the first shot's flat-looking opening. No general shape threshold is used by the app.

On a copy of the same entry in Edge, sought all three MP4s, chose the PNG in each shot, reapplied the middle push-in, same three WAVs, captions and banner. The two new jobs completed in one attempt. CPU assembly reused the three previously encoded silent segments from the existing PNG control. The separate Review render produced a new artifact with that control's exact bytes, SHA-256 `57d9bf7345ca6093940c5d96c2354be38ae2e3617168f3800a9b01e2eaaf77f4`. 450 frames, 15 seconds. Maximum measured left extension 1.35%. All 705 AAC packets with timing and the entire decoded PCM matched the old Wan master. Six older masters rehashed. No new GPU job. This is a replay of an existing remedy via new controls, without a new visual generation claim.

## Boundaries for integration

- The option in `reference_cut.selection_options_with_dimensions` comes from a live, account-scoped grant and the exact frozen prop. Recheck both blobs in `daily_assembly.compare_prop` for every request. Hand-imported MP4s, arbitrary character assets and unrelated clips have no shortcut. See the managed-prop case in `tests/test_daily_comfy.py`.
- Run `npx --no-install playwright test e2e/daily-prop-comparison.spec.ts e2e/daily-detail.spec.ts` on a built UI. These are fixtures with synthetic browser media. Separately repeat the operator check in the installed app with real managed output.
- Keep the receipt and caption UI in [#304](https://github.com/nugamak/AIContentFactory/pull/304) and the preflight tests in [#303](https://github.com/nugamak/AIContentFactory/pull/303). No dependency on their new fields. No change to scheduling, queue execution or existing recipes.
