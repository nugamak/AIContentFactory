# Review · phrase to immutable excerpt

Dependency [#274](https://github.com/nugamak/AIContentFactory/pull/274) at `a190d46008152bbda4c5c2ddb6589e5349a1a744` already handles Discovery terms and source cues across suggestions. This adds an exact phrase **inside one open transcript window**, using [Transcript](../../frontend/src/review/Transcript.tsx), [phraseHits](../../frontend/src/review/phraseHits.ts) and [ReviewEditor](../../frontend/src/pages/Review.tsx). No new editor, decoder, package or media license. Retain the separate changes from #291 and #267 if integrating their Review UI later.

## Reproduction

From `frontend`, with the existing lock and Node 24, run `node --experimental-strip-types --test tests/review-phrase.test.mjs`, `npm run build` and the existing desktop Playwright harness with `e2e/review-boundaries.spec.ts`. Check repeated occurrences, whole-word boundaries, 6002 tokens, RU/EN input, invalid or overlapping clocks and positions outside the original preview. The browser fixtures audit writes and seek a media double. They do not prove export.

For a real local run, use an authorized source with timed words and retain v1. Open a rendered suggestion. Find consecutive original words, select an occurrence, cue the immutable preview and check the paused time against the **v1** start. Confirm that cueing does not edit anything. Select the draft action, manually adjust the ends if needed and explicitly save. Wait for save to settle, reopen, render through the existing queue and verify the current version and artifact. Try a second start as a draft without saving. A subtitle correction must never stand in for ASR or modify sound. Removal in the middle and new speech synthesis are outside this action.

## Isolated Windows source run

Local CC source *Tears of Steel*, Blender Foundation, [film site](https://mango.blender.org/), SHA-256 `efa9062d9cdb7a338e40ad530dfdf234806743f29ae6a1a136b97ece4e588e8f`. Used an isolated copy of the #274 account with the existing ASR. No media or account export in Git. Edge with real API, CPU worker and FFmpeg. No installed-package, recognition accuracy or listener claim.

- Clip 3, source words 111–120 inclusive. The ten-token ASR query begins “How’s it looking” and ends “about 10 minutes”. Match at 196.760 s cued 0.350 s into the preview starting at 196.410 s. Selecting the range left the persisted last index at 140 until Save.
- `s1.seed/1` range [196.410,226.310) → `s2.editdoc/1` [196.410,200.790) s including standard handles. v1 `01MA22H9TZW32NDAZQFP0RVH51` → v2 `01MA22SFZ0BSZK1SQ0FDYMMC4Y`. The two completed CPU jobs produced independent masters.
- v1 `01MA22RTP6N2W1T52DJVF7XRMA` SHA-256 `c7239d75cc42fe6d322662ad5dd27294ef62b0410a85626e34ec9a8294cc2c5b`. v2 `01MA22Y3WF0KB5Q9011B6V1829` SHA-256 `08f5bd381b8a0cc922c1e9c5a229103e34fe756538fa0e06b92b399cef211dcf`. Both files and all ten original artifacts rehashed after the edit. The v2 video has 131 frames at 30 fps (4.3667 s), stereo audio 210240 ticks at 48 kHz (4.380 s). Both start at zero. No approval or publication.
- Reloading immediately after the save HTTP response initially left render disabled in that tab. A fresh session loaded v2 without a second save. A subsequent reopen and reload verified the exact current master and unchanged source words/captions. An alternative 114–115 draft left v2 intact. Retest interrupted saves in the combined app. No fix to session recovery claimed.
- Clip 5, “you forgot me on earth”, original at 385.060 s, preview at 2.190 s. A 1.69 s internal pause withheld the shortcut. No persistence. No attempt to fill missing speech (#275).

## Limits for the editor

The 500 ms gap matches caption grouping. It does not identify a sentence, a speaker, music or silence. The draft shortcut also abstains on reversed, zero-length or overlapping time spans. Manual word controls remain. Identical time gaps around hypothetical silence and music produced the same cue. With no recognized words the query cannot manufacture matches. A transcriber error can still create an apparently continuous phrase.

Timing-only replay on three saved Russian stereo ASR pairs with neutral channel labels (01, 06, 07) yielded 968 continuous, 210 gap, 107 overlap and 16 invalid adjacent pairs. **24** channel changes passed the continuity test. A channel change is not proof of a speaker change. The English window returned 215 continuous and 39 gap pairs. These checks cover branching only. No human labels, false-positive rate or measured editorial time saving. Review source audio before keeping a cut.
