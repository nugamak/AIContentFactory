# Review speech boundaries · Windows · 2026-12-16

Isolated, on-demand editor aid against base `b758fbac6feae31c7da78857e02d40c492cc7e3c`. Keep the selector, ASR and master unchanged. No human listening result yet.

## Why check a saved cut

In the [DataHive sample](https://huggingface.co/datasets/datahiveai/russian-conversations-sample/tree/1d22534f5a9ef4a377bc42faeb456d456ce29850) (CC BY 4.0), RU 15 has a 580 ms transcript gap around 74.310 s. The existing zero-duration and long-word warnings cannot identify sound in that gap. Three overlapping left-channel decodes of this location placed a word across it. These are correlated estimates from the same model. Whether the word sounds cut is open. No media or external model code is included.

Use Review on a clean S1 suggestion or saved clip with the original analysis WAV still present. Select **Check speech at cuts**. Read the SOURCE time and reason, cue the S1 preview if available, then **Download report JSON**. The report retains the version, input digests, original range and both word indices and padded times for each alternative. Match the displayed word time to the editor selector if editing manually. Preview coverage can end before a proposed extension. Draft changes hide the check. No candidate is applied, rendered or approved.

- `WORD_INTERVAL` means strictly inside an ASR interval, possible with overlapping labels. This branch is covered synthetically.
- `ACTIVE_GAP` requires a recorded speech interval spanning the cut ±60 ms and three adjacent 40 ms mono PCM blocks at roughly −32 dBFS RMS or higher. Background audio may qualify. Quiet speech and channel cancellation can be missed.
- Up to two outward word choices within eight seconds and editor context. Keep the opposite edge fixed, reuse `editdoc.derive_range`, require a gap ≥250 ms with three blocks at roughly −42 dBFS or less, outside timed words. These experimental bounds imply no semantic preference.
- A click reads the full cached WAV for identity verification. Missing or changed inputs disable the result. No reanalysis, persistent state change, billing or extra dependency.

## Replays

All 18 masked variants from nine comparisons reproduced the original word-derived cuts. Four distinct SOURCE points were flagged for signal, including two in [Tears of Steel](https://mango.blender.org/about/) (Blender Foundation, 2012, CC BY 3.0) at 23.900 and 45.264 s where the soundtrack complicates interpretation. Neither film point offered a quieter extension. Other flags and controls below used the real Review API on temporary test databases with recorded transcripts and analysis PCM. The harness supplied fixture source and preview metadata, ran selection and ranking, and seeded each requested cut before the check. All five reads matched the direct diagnostic. Artifact, job, item, edit-version and decision row snapshots were identical around each GET.

| Recording | Original cut, seconds | Result in recording seconds |
| --- | --- | --- |
| RU 15 | 25.290–74.310 | ACTIVE_GAP at end. Alternatives 76.600 and 81.570. The former still leaves a dangling verb in the transcript. |
| RU 15 | 25.290–76.600 and 25.290–81.570 | Neither end flagged. Two decodes at 81.570 disagree with the quiet signal. |
| RU 04 | 96.500–121.300 | No flag. |
| RU 04 | 96.500–127.850 | ACTIVE_GAP at end. Alternative 133.870. Subtract 40 s for this excerpt's API times. |

Local recording fingerprints (SHA-256 of analysis WAV, then transcript)

- RU 15 `596994809015127d7be2e6dd09353dc774ca436c50374634608eec08c51909b7` / `2afb1296553dc003da6475ef6fc9b527d7b415f76225969e39ec65bfb0959e44`
- RU 04 `a773249422542ce0fdf0d72583e500bfde813891c73abb405ea8691eb1814448` / `2b1a33bbfb2fe9c854a3712f5ae3f73aef13e70c9a7ae9a895cec6042987489c`

Reproduce the synthetic controls with `python -m pytest -q tests/test_review_edge_check.py tests/test_review_s21.py`. In frontend run `npm run typecheck`, `npm run build` and `npx playwright test review-boundaries.spec.ts` with BASE_URL pointing to the built app. Browser tests use fixture requests. Human evaluation of both edges, questions and replies, standalone meaning, pauses and repeated content remains pending. Keep this a draft. The local punctuation sensitivity trial changes no production ordering.
