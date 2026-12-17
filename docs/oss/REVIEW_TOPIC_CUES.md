# Finding spoken words from a Discovery topic in Review

Open a [declared YouTube original](YOUTUBE_LOCAL_ORIGINAL.md) in Discovery and follow the completed run to Review. Expand **Find clips by Discovery topic**. Try the original query, then replace it with terms in the language of the recording. Only the local finder changes. Reopening restores the original topic. The first import of that source must have a topic. A reprocessing run, a different account and an unrelated copy cannot inherit it from a public video ID.

The operator sees the original rank, distinct matched words and first matching source timestamp. Click to open the existing suggestion preview paused 500 ms before that point (clamped at its start). An unsaved edit blocks navigation. An edit extending outside the preview may contain a match with no corresponding preview time. Review reports it unavailable. No seek into a master, new render, change of boundaries, approval or new source query.

## Scope of the evidence

- The Review query checks both sides of the original account, upload, source and local Discovery association. No inferred platform metadata. No schema change.
- Only expanding the finder reads the current filter's reviewable suggestions with previews, using the existing edit endpoint. For each clip the response must still match item ID, item version and edit version. Failed or stale reads produce an incomplete indication. Context words, nonpositive word lengths and words extending beyond the saved interval are ignored. Unsaved changes and replacement caption text are not evidence of speech.
- Match on lowercase NFC runs of letters and digits. Distinct overlap first, then the original rank. No stemming, translation or inference about meaning. Empty results leave the full list and all saved decisions intact. The query stays in the component. S1 selection, QA, ASR and immutable preview timing do not change.
- A saved range can include an incorrectly timed ASR word. This feature shows where to listen. It cannot supply missing speech or certify the meaning of a clip.

## Windows replay, 2026-12-16

Code base `3309389bbe60839f8d9259cd0c41040963834062`. Reopen the real import `01M9ZRKYFEX52G8RDVMRR7145R` after restart. The input came from the separate #273 trial. This change uses the original #262 data contract and runs without #273. File SHA-256 `efa9062d9cdb7a338e40ad530dfdf234806743f29ae6a1a136b97ece4e588e8f`. Local review excerpts of [Tears of Steel](https://mango.blender.org/about/), © Blender Foundation 2012, CC BY 3.0. No media distributed.

The public query `Blender open movie science fiction robots relationships` produced one exact timed hit. Rank 1 included **robots** at 49.930 s, outside its truncated label. It was in the next scene. Explicitly entering `robot robotics robots` found ranks 1, 2 and 4. This separate refinement was chosen after inspection. It is not a blind quality measure. An absent term returned no hits and left five clips. At 1440 and 390 CSS pixels the panel stayed within the viewport. Reload restored the search topic. There were no write requests during the finder trial. The same ten job records had SHA-256 `03c49e16ebd9d60e53b73013d16bb6cca38a7c29bd1b3b938a7de01f4e79ea8f` before and after.

| Action | Source seconds | Expected paused preview seconds | Observed |
|---|---:|---:|---:|
| Original query, clip 1 | 49.930 | 25.530 | 25.530 |
| Refined query, switch to clip 2 | 349.160 | 3.380 | 3.380 |
| Single word, return to clip 1 on mobile | 33.490 | 9.090 | 9.090 |

Acceptance required the right preview path, decoded media ready, paused and within 2 ms of the expected **player clock**. These are browser times, not sample-accurate word labels. The initial prototype consumed the second cue before navigation completed and left the new player at zero. Only the destination editor can consume it now. Local replay JSON SHA-256 `b0ffabeeb3c122ad11a2fd726e9d327b9fcfaa7ff6d6e6816f29e0aa525a5ba8`.

## Editorial assessment, separate from the matcher

The following judgments compare the saved ASR, source ranges and [publisher dialogue cues](https://download.blender.org/demo/movies/ToS/subtitles/TOS-en.srt) after selection. The reference was not supplied to the pipeline. No human listening or publication approval.

| Original rank and source seconds | Assessment |
|---|---|
| 1 · 23.90–54.24 | Strongest direct robot/relationship question and reply. The opening intersects cue 1. Check that first word and listen around 44–50 s before retaining the unrelated transition. |
| 2 · 345.28–388.96 | Repeats the question but includes a different reply. Ends during another exchange shared with 5. Avoid treating the two as independent highlights. |
| 3 · 196.41–226.31 | Countdown has a question and a reply, weak topic fit. End intersects a name in cue 25. |
| 4 · 298.96–341.46 | Rehearsal repeats part of 1, with pauses and the reply outside the clip. |
| 5 · 382.87–412.09 | Alternative standalone emotional exchange with an apology around 407 s absent from ASR. Check a possible clipped opening, long pause and crew line by ear. A word-only filter misses this one. |

For a human shortlist inspect 1 and 5 first. Do not silently hide 5 or change S1 ranking based on this recording. The missing later dialogue remains a separate coverage issue.

## Reproduction

Run `pytest -q tests/test_review_topic.py tests/test_review_s21.py tests/test_youtube_original.py`, then `npm --prefix frontend run test:unit` and `npm --prefix frontend run build`. Against the isolated server run `npm --prefix frontend run test:e2e -- review-topic.spec.ts review-boundaries.spec.ts review-run-results.spec.ts review-master-selection.spec.ts`. Synthetic browser tests cover routing and drafts separately from the real playback check.
