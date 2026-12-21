# Original editorial workflows · v1

Extends [#296](https://github.com/nugamak/AIContentFactory/pull/296) at `a0d2e78665c37fed5ce6d424d3076fbc487d7bc1`. Its eight [original examples](ORIGINAL_RECIPE_TRIALS.md) and four revenue categories stay in place. No extra Daily slots or new publishing route. The three treatments here extend the existing Story angle selector. A recording takes the editor to the current account's Review inbox, without creating an empty ShotPlan or starting ASR.

## Handoff to design

Use [recipes.ts](../../frontend/src/creative/recipes.ts), `RecipeCard`, `recipeCard` and `sourceCard`. From the repository root run `node --experimental-strip-types tools/oss-probes/original_cards.mjs` with Node 24. This produces paired RU/EN objects in `kadrdeck.editorial-cards.v1`. Join translations by stable ID, never by title or list position. The local example manifest is keyed by the same ID. A demonstration has its own identity and cannot become the user's master.

- Render the editorial label, name, category, version, beat preview, inputs, capabilities, rights, disclosure or placement checks, process, voice, subtitles, call to action and resource estimate. A preview is an authored sequence or example steps. Show actual video only with a verified separate example. There is no trend signal, platform metric or inferred income.
- On a **new** storyboard use `open.template` and `open.angle` with [OriginalBrief](../../frontend/src/creative/OriginalBrief.tsx). Never overwrite a saved board. Use the existing subject and layout controls. Deliberately decide which images to use. The fixture labels are not permissions.
- For `open.section=review`, retain the active account and choose a permitted recording with a timed transcript and suggestion preview. Check question, answer and post-answer gap in source time. Save a version, render and inspect that version's master. Preserve the existing source audio, rights and original. A source excerpt inherits its actual format and range. No fixed 15 s promise or platform payout. Search enhancements belong to the separate #274 chain.
- Resource preflight applies only to the local path. For still treatments allow three prepared PNGs, three cleared WAVs up to 5 s each (or a provisioned CPU Piper voice), 15 s of picture assembly, one mix and one Review render. No paid calls or video model needed. Source excerpts need an existing transcript and the selected local render. Local computing, rights, distribution and acquisition have no quoted price here.

## Trials

Run [original_layouts.py](../../tools/oss-probes/original_layouts.py) with the same owned vertical drawing and the existing FFmpeg path as #296. Use one owned prop and the three corresponding style images per case. Open Creative Library → Storyboard, choose the category and angle, then freeze. Assign once in an isolated profile. Retain the prepared files, add each saved line with its own caption, and render the current version. Compare the returned ETag, downloaded file hash, assembly ID and edit binding. Never approve a fixture.

| Story angle | Test input and check | Actual Review artifact | SHA-256 |
|---|---|---|---|
| Sponsor / creator demo | Disclose the demonstration in line 1. Reserve space at left and add a title box. Use a separate owned concept graphic at [6,9) s. Require a real agreement and disclosure review before production. | `01MA21JD8C2GNK5FJA62XGTXPY` | `3a70421e65d85aaf0c020da34e5944c3394428b96532497e55958724496bdcf1` |
| Creator / lesson | A left-aligned sheet, overlaid guides, then both gaps visible. Check against the drawing, not a purported platform safe area. | `01MA21N9PAQHD96B3MNJWA9ATA` | `999567ea592b2b596fc94f61461c018eb63661ad8d1649a72577f0bad322cb1b` |
| Creator / story | One drawing, two copies and a visible cut line. Ask the viewer to count the cards. No fictional customer or sale. | `01MA21RBYKATM8MR34BJH5EWJR` | `7b9f0059c4c70909d3335ddd7feb1096c1bb4d52a98986fb53b2c3c1606ac2a4` |

Windows from source. Local asset preparation via the API, interaction in Edge from editable plan to Review. Nine original Russian lines, local Denis, three assemblies and three Review masters. Each completed MP4 has 450 frames in 15 s, 30 fps and one stereo AAC stream with 720000 samples per channel on the 48 kHz timeline. Original speech is mono. Cross-correlation against each selected WAV peaked at the intended scene start on 9/9. No decision or publication. Human listening, real terms, external attachments, EN media for these angles and the installed build remain open.

## Check the limits of reuse

Replay the [#296 counterexamples](../../tools/oss-probes/original_story_cases.py) with just the pairs containing a new treatment and the same isolated predicate from #292 at `f8f2f593c464217846ad26a91faf08fcec7dedb0`. Use recipe order and both languages. These are authored diagnostic cases, not measured error rates for production.

- 54/54 different pairs passed. Changing only the opening and rotating beats failed in all 12 controls. Six translations passed as distinct. Copying all location labels onto different scripts caused 54 rejections.
- Sharing only the final beat yielded 52/54 passes. In English, “Original on a sheet” and “Original sheet” scored 0.8966, “Margin guide” and “Margin guides” 0.9565. In each case two similar location labels failed the existing novelty requirement despite new actions. Inspect paired compositions and localization before deciding. Preserve useful variations.
- Across 27 new Russian picture pairs the minimum central ordered luma MAE was 25.909/255 (sponsor and creator demo). Same sampling as #296, no classification threshold. No changes to the scheduler.

Original scripts and locally authored layouts. No competitor videos, commercial prompts or templates. No added dependencies. [Earlier provenance and redistribution review](ORIGINAL_RECIPE_TRIALS.md#generation-control-and-rights) applies. No finished customer endorsement or legal clearance is implied.
