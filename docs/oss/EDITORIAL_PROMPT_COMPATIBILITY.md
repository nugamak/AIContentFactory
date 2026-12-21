# Editorial prompt compatibility

Stage 5 · 2026-12-21 · Windows · USD 0. [Eight original cards](../../tools/oss-probes/director_cards.py) and [resolved examples](EDITORIAL_CARD_EXAMPLES.json). This is a probe outside the application. No prompt store, template import, GPU execution, new tool grants or product UI.

## Evidence and boundaries

| Public reference | Observed scope | Applied idea |
|---|---|---|
| [Lava Media](https://www.lavamedia.ru/) | Brief entry, portfolio and project descriptions | Start from an owned input and state the desired output. |
| [Neirochat](https://neirochat.io/blog/prompts/prompty-dlya-video) | Exact page inaccessible. Other articles were excluded. | UNKNOWN |
| [Promptstudio](https://vc.ru/promtstudio/3021156-prompty-dlya-sozdaniya-video) | Public article separates planning, hooks, shots, continuity and product tasks. | Use distinct actions for a hook and a revision. |
| [Elser guide](https://www.elser.ai/blog/elser-ai-prompt-guide-image-video-prompts) | Indexed first-party excerpt only. Stage-specific visual instructions. | Separate motion from a locked appearance. |
| [Elser panels](https://www.elser.ai/blog/comic-panel-to-video-prompts-manga-webtoon) | Indexed first-party excerpt only. Short storyboard tests for licensed art. | Validate one shot before expanding. |

No vendor examples, assets, templates or wording were imported. Rights to a submitted product, artwork, recording, voice or advertisement require independent checks.

## Handoff for the existing editor

- Keep [#298 RecipeCard](https://github.com/nugamak/AIContentFactory/blob/a4f2eadcd06d330bcca0ad8b09d276946e24c463/frontend/src/creative/recipes.ts) as the navigation and rights context. Use the existing editorial IDs, version 1. The hook, script, board, offer, reference, actor, repair and excerpt actions are prompts within those cards. Use the existing excerpt selection in Review. No trend claims or automatic edits.
- The [Factory prompt renderer](../../factory/backend/ai/prompts.py) serializes values once. Show required fields, language, purpose, source, requested capability, digest, permitted actions and the actual target separately. An explicit reference digest is a request for a capability. It supplies neither file access nor rights. Disable text-only submission for the image card. Negative instructions are unsupported in this probe. No downgrading, tool access, credential fields or executable imports.
- The [provider registry](../../factory/backend/ai/registry.py) test replays the board request on MockAIProvider and AnyModelProvider with httpx.MockTransport. Both see identical messages per locale. The two artificial model IDs prove only routing and serialization. A digest covers the template projection. Pin actual connection and model revision separately on the host. A draft can still contain false claims. Human checks of facts, rights, offer and destination remain necessary.
- [#308](https://github.com/nugamak/AIContentFactory/pull/308) and [#323 §G](https://github.com/nugamak/AIContentFactory/blob/163221b0d6db2ae9469c7c438e503a992fbc5cda/docs/WORKFLOW_CONTRACT.md) support one account-owned RU scene instruction. The repair card fits that narrower path. It creates a new CreativeVersion only on explicit save. The host fixes the Qwen digest and no tools. The English projection stays in preview for this action. Save, request a proposal, apply and save the plan are separate steps. Imported text has no privileges. The probe accepts only known IDs. It does not sandbox imported code or allow arbitrary skills.

## Replay

Run `python -B -m pytest -q -s tests/test_oss_director_cards.py tests/acceptance_director_skill.py`. On the main baseline 8cd4adaa30a3e4d5923a530bd48417f342657154 the first 29 controls passed. The optional module skipped because the scene service is absent. On an isolated archive of #323 `163221b0d6db2ae9469c7c438e503a992fbc5cda` with only these two tests and the probe added, all 30 passed in 11.54 s. The AI response and GPU fixture were mocked. The local host API, SQLite versioning, worker and account checks ran. Replaying a request gave one job, scoped to shot 2 of 3. Both latest and explicit version reads returned the unchanged original plan. The correct read path is /documents/plan/{id}. No installed application run, general model swap in the scene editor or subjective evaluation is claimed.
