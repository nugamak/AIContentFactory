# Daily · inspect a single-object Wan prompt

Base `8cd4adaa30a3e4d5923a530bd48417f342657154`. Extends the managed manual path from [#263](https://github.com/nugamak/AIContentFactory/pull/263). [#271](https://github.com/nugamak/AIContentFactory/pull/271) and [#285](https://github.com/nugamak/AIContentFactory/pull/285) have separate sequence and motion logic. Do not use this preview to describe their inputs.

## Editor check

For a frozen 9:16 plan with one fictional character and one owned object PNG attached to a five-second direct shot, open **Daily → Edit a video from references → Generate a take** in a configured managed workspace. Compare the displayed positive text against the artwork and the locked scene before consenting. A goal to keep a blue cup intact and an action to remove its handle can both reach Wan. Save a corrected plan version upstream if needed. No automatic rewriting, warning classifier, extra provider call or authorization change.

[DailyComfyTake](../../frontend/src/pages/DailyComfyTake.tsx) displays the optional `prop_prompt` as plain text with preserved line breaks. [daily_comfy.status](../../factory/backend/services/daily_comfy.py) returns it before a job exists, after the same account, snapshot and object checks. The value comes from `_scene`. [wan_prop.condition](../../factory/backend/creative/wan_prop.py) assigns it directly to positive node 4. No client reconstruction. The negative node, reference slot, rights, model and seed remain unchanged. The field is absent from unsupported, text-only and queued results.

| Layer | What reaches the next stage |
|---|---|
| Character and plan | [contracts](../../factory/backend/creative/contracts.py) and [compile_plan](../../factory/backend/creative/compiler.py) freeze card version, roles, instructions and warnings. [daily_dialogue.directions](../../factory/backend/services/daily_dialogue.py) returns the selected voice and shot words. A pronunciation trait is not an applied phonetic override. |
| Director | [DirectorControls](../../frontend/src/creative/DirectorControls.tsx) and [direct_shots](../../factory/backend/creative/director.py) preserve or warn on axis, world and light continuity in explicitly connected shots. A change of light direction can override continuity. |
| Manual Wan with no reference | Goal plus compiled prompt. A 55 mm lens and the staging coordinates reached text in separate controls. No guaranteed physical camera. |
| One managed prop | PNG digest through node 12, reference in node 6, reference latent trimmed before decoding. Positive text is goal + location + action. No separate lighting, camera, style, traits, line or staging fields. Keep constraints visible inside the goal/action if required. |
| Existing still | [push_in_filter](../../factory/backend/creative/still_camera.py) runs a centered 2D crop when selected. Planning fields alone never relight or regenerate a selected picture. |

## Reproduce the preflight

- Run `python -m pytest -q tests/test_daily_comfy.py` with the project environment. The owned-prop test compares the status string with the exact queued graph, checks an unmanaged endpoint, cross-account lookup, stale grants and revocation. No actual generation.
- In `frontend`, run `npm run build` and the existing Playwright harness with `e2e/daily-detail.spec.ts`. Check the 390 px fixture, literal angle brackets, text-only absence, fresh consent, unchanged request body and disappearance after submission.
- Windows source trial, with a disposable DB and configured capability simulated. 18 new frozen versions × 3 shots. 46 accepted PNG prompts matched the graph exactly. Seven text-only requests had no object field. The multi-reference shot was rejected with `COMFY_SHOT_UNSUPPORTED`. Invalid binding was independently rejected with `INVALID_CARD_SELECTION` during planning. No GPU worker or model submission. The 53 valid inputs retained identical positive/negative, direction, reference and seed values relative to the parent. The workerless GET-only Edge check matched the actual text on two versions, including an intentionally impossible instruction.
- In the same three-scene setup compare the original with a changed line, angle, global style, light override or second character-card revision. Changing a plan hash also changed all three KSampler seeds even when all three positive texts matched. Keep the original artifacts. Do not infer generation reuse from unchanged instructions or an FFmpeg cache hit. Do not compare identity across new seeds as if it were a controlled A/B.

No new runtime dependencies, model files or third-party templates. Local owned illustration and fictional production notes. The existing [MIT optics notice](../../factory/backend/creative/licenses/open-story.txt) stays with the planner. The earlier spout observation under #289 remains an output-quality question. This change only exposes input contradictions. Human evaluation and the installed build remain open.
