# KadrDeck monetization workflow reuse

Focused supplement to the [inventory](OSS_COMPLETE_INVENTORY.csv), 2026-12-17. Factory base [1376d9a028383cf7b13d59890e82012712517e2f](https://github.com/nugamak/AIContentFactory/tree/1376d9a028383cf7b13d59890e82012712517e2f). The six GitHub IDs are distinct from the existing rows. No change to historical rankings. The only running product path in this trial was the existing local edit and Review path. The examples live outside the product catalog.

## What to reuse, in order

| Decision | Small addition | Accept when |
| --- | --- | --- |
| ADAPT | Three editable five-shot briefs with a second opening, using Page2Video's timing idea. | Only the first line changes in the alternate. The original plan, evidence, edit and exact master stay pinned. |
| ADOPT | Existing reference, banner and Review checks plus a manual release checklist for offers and claims. | An unverified statement, asset, placement or destination keeps the package on hold. Human approval stays bound to one master. |
| TEST FIRST | One Vinci-style still-to-shot link inside a saved plan. | Reuse an authorized still by digest. Reject missing inputs, wrong accounts and stale versions before provider dispatch. Compare identity preservation with a local still edit before paying for motion. |
| ADAPT | Read an existing aggregate report for an owned destination using OpenGittr's three views. | Match account, variant, master, approved destination, period and report identity. Reimport does not duplicate counts. Unknown attribution remains unknown. |
| TEST FIRST | Prepare an ordinary VK attachment handoff only if an authorized destination needs it. | An upload error or uncertain receipt cannot mark delivery. A separately verified platform result and any program-specific evidence are required. |

The first item is an offline prototype. For the second, only existing gates ran. The remaining items are proposals. No second renderer, service, workflow engine, database, tracker, SDK or skill installation in Factory.

## Source boundaries

All six upstream default heads were rechecked. Read paths relative to their linked trees. For the first five, local archive revisions and the Git blob identities of the selected files matched GitHub. All six were source reviewed. Runtime scope is given per row.

| Upstream · GitHub ID | Branch · commit | Selected source terms | Decision · subset tested |
| --- | --- | --- | --- |
| [page2video/remotion-product-video-skill](https://github.com/page2video/remotion-product-video-skill/tree/2ffe714bb61efe2f69a0c74d6d08f00d77eda8a1) · 1249942642 | main · `2ffe714bb61efe2f69a0c74d6d08f00d77eda8a1` | [MIT](https://github.com/page2video/remotion-product-video-skill/blob/2ffe714bb61efe2f69a0c74d6d08f00d77eda8a1/LICENSE) · Page2Video | ADAPT · metadata function |
| [tryvinci/vinci](https://github.com/tryvinci/vinci/tree/0c19ee5719a5582b652b39a4f764828528a36b34) · 1348883564 | main · `0c19ee5719a5582b652b39a4f764828528a36b34` | [MIT](https://github.com/tryvinci/vinci/blob/0c19ee5719a5582b652b39a4f764828528a36b34/LICENSE) · Vinci contributors | TEST FIRST · recipe loading and interpolation |
| [vkbottle/vkbottle](https://github.com/vkbottle/vkbottle/tree/5c22a3e49d63448282e5cbac04f588817d919da8) · 211668268 | master · `5c22a3e49d63448282e5cbac04f588817d919da8` | [MIT](https://github.com/vkbottle/vkbottle/blob/5c22a3e49d63448282e5cbac04f588817d919da8/LICENSE) · timoniq, axd1x8a, luwqz1 | TEST FIRST · mock transport only |
| [OpenGittr/ogtr](https://github.com/OpenGittr/ogtr/tree/c6ee41138f3619ef6a424f7ee1a8c01da59b441c) · 1306912201 | main · `c6ee41138f3619ef6a424f7ee1a8c01da59b441c` | [MIT](https://github.com/OpenGittr/ogtr/blob/c6ee41138f3619ef6a424f7ee1a8c01da59b441c/LICENSE) · opengittr | ADAPT · SQL in SQLite |
| [ardasnturk/promo-templates](https://github.com/ardasnturk/promo-templates/tree/255268586926184c0e5a44eb072c4a38ba1d9b43) · 1441301130 | main · `255268586926184c0e5a44eb072c4a38ba1d9b43` | [MIT](https://github.com/ardasnturk/promo-templates/blob/255268586926184c0e5a44eb072c4a38ba1d9b43/LICENSE) · Arda Sentürk | SKIP · loop arithmetic |
| [tengbot/aiads-skills](https://github.com/tengbot/aiads-skills/tree/7130c09a28049780a26d6b768d6b57d30330270c) · 1261934464 | main · `7130c09a28049780a26d6b768d6b57d30330270c` | No grant found | SKIP · source only |

MIT covers the selected first-party code and accompanying documentation with the copyright and permission notice retained in copies or substantial portions. No third-party implementation, skill text, media or weights are shipped here. Separate rights apply to logos, photographs, font and music files, dependencies, models and output use. The [Remotion pricing page](https://www.remotion.dev/pricing) describes a free tier for individuals and companies of up to three people and a Company License for ineligible users. Verify the [actual license](https://www.remotion.dev/license) before considering it. Neither TS trial loaded Remotion. All trials used local CPU and zero paid requests. Future infrastructure, service charges and eligibility remain unverified.

### Page2Video

`SKILL.md`, `src/data/sample-product.json` and `src/ProductIntro.tsx` define `ProductVideoData` with brand, productName, tagline, features, cta, brandColor, optional logoUrl, imageUrls and optional format. `calculateProductIntroMetadata` returned 1080×1920 and 1920×1080 at 30 fps, 450 frames each. `ProductIntro` uses five 3 s scenes and displays up to three features. Keep the durations in seconds. Use one owned local image per shot and a demonstrable check instead of the hardcoded sales copy. Disallow automatic URL retrieval through `resolveImageSrc`. A seller page is untrusted input and its content does not grant rights.

`package.json` 0.1.0 uses TypeScript ^5.4.5, React types and Remotion CLI/renderer ^4.0.290. Windows Node tested the metadata only. Python 3.11 can consume plain fields without a JS runtime or server. No browser render or store extraction.

### Vinci

`skills/product-reveal-5s/{vinci.yaml,workflow.yaml}` v1.0.0, `packages/skills/vinci_skills/loader.py` and `packages/protocol/vinci_protocol/models.py`. Ran `validate_skill_dir`, `_load_one`, `WorkflowSpec` parsing and `interpolate`. The still node output `asset:fixture-17` reached `reveal.params.image` with numeric duration 5 and 9:16. A missing required prompt became an empty string at interpolation. A missing upstream node raised `KeyError`. Validate nonempty fields and a same-account artifact independently. Five seconds would require a deliberate replan of a three-second slot.

The skills and protocol packages target Python ≥3.11 with PyYAML ≥6 and Pydantic ≥2.6. Windows used 6.0.3 and 2.13.5. No daemon, registry install or t2i/i2v execution. The manifest's USD 0–0.80 estimate and `cheapest` preference cannot enforce a cap. No model or provider terms were cleared. Separate `packages/olf/LICENSE` (Apache-2.0) and `packages/olf/vinci_olf/camerawork/LICENSE` (CC0-1.0) are outside this selection.

### VKBottle

`vkbottle/tools/uploader/video.py` calls `video.save` in `VideoUploader.get_server`. `raw_upload` returns the reservation after calling `base.py`'s `upload_files`. The latter parses JSON and the caller ignores the body. Under a synthetic transport, group 42 and `wallpost=False` returned `video-42_17` even when the upload body had a synthetic error. With no file or link, the mock saw a second save before `ValueError`. This establishes wrapper behavior under those inputs only. No token, network or platform response was involved.

Validate the source before reservation. Restrict size and upload hosts, avoid the link/GET path, and redact query strings and debug payloads in `vkbottle/api/api.py`. File reads buffer the contents. Require reconciliation on uncertainty. `pyproject.toml` targets Python ≥3.10 and <4. Windows 3.11 used the pinned uploader with isolated aiohttp 3.14.5, aiofiles 24.1.0, vkbottle-types 5.199.99.22, Pydantic 2.14.4, vbml 1.1.post1, choicelib 0.1.5, typing-extensions 4.16.0 and colorama 0.4.6. An in-process client is possible. Hold SDK adoption until error semantics and dependency compatibility are resolved.

[VK's program description](https://vk.company.ru/ru/press/releases/12423/) and [Ozon's seller explanation](https://seller.ozon.ru/media/boost/vneshnee-prodvizhenie-novyj-instrument-dlya-prodavcov-na-ozon/) describe an AdBlogger program with product offers and attributed purchases. Ordinary video upload proves none of creator eligibility, offer acceptance, AI-content eligibility, card attachment, moderation, purchase or payout. Preserve the issued link and card as provided. Verify current account and offer terms manually. No AdBlogger API contract or income was established.

### OpenGittr

`backend/handlers/stats.go` scopes `GET /api/v1/stats/utm` to the authenticated organization and viewer. `backend/services/stats.go` supplies the retention boundary. `backend/models/stats.go` returns `source_analysis`, `medium_analysis` and `campaign_analysis` with `utm_value, link_id, code, url, clicks`. Ran the three actual SELECT expressions and `visibleLinkJoinFilter` from `backend/stores/stats.go` on SQLite in memory under Windows Python 3.11. Two of six fixture events survived per view. Another organization, another user's private link, an older event and untagged traffic were excluded. These are three breakdowns of the same two clicks. They cannot establish six clicks, unique buyers or revenue. The query checks the click organization. It does not establish a KadrDeck account or master binding.

The service needs Go 1.26.1, GoFr, MySQL, authenticated access and redirect infrastructure. No Go server, MySQL, URL resolution, GeoIP or auth middleware ran. Keep the report shape only for existing first-party data. Exclude individual IPs, raw referrals and tracking redirects. Never rewrite a program-issued URL. Hosting or collecting new events is outside scope.

### Promo Templates

`templates/src/Root.tsx` and `templates/src/CringeChat/CringeChat.tsx` are entertainment compositions. `templates/src/Loop/loop.ts` ran with five 90-frame sections. `makeCycle` and `locate` mapped frames −1, 0, 89, 90, 449, 450 to indices 4, 0, 0, 1, 4, 0. `loopSounds` placed a 12-frame sound starting at 444 at both −6 and 444. Preserve finite cuts and single audio in Daily. The upstream `LICENSE` explicitly contains MIT plus a Remotion notice despite GitHub's NOASSERTION metadata.

`templates/package.json` 1.3.0 targets Node ^20.19, ^22.13 or ≥24 with React 19.2.3, Remotion 4.0.538, Google Fonts/media helpers and Zod 4.5.4. No native Python API. Pure timing works without a server. Full rendering, font downloads and audio rights remain unverified. No demonstrated advantage over the existing compositor.

### AIADS Skills

`templates/ad-brief-template.md`, `templates/creative-variation-template.md`, `prompts/product-video-ads.md`, `.agents/skills/creative-variation-skill/SKILL.md` and `.agents/skills/product-video-ad-skill/SKILL.md` were reviewed remotely. No explicit reuse permission or SPDX grant was found across the 30 files. Commercial permission remains unknown. No copy, translation, installation, prompt import or agent execution. Windows can read the Markdown/YAML as data. No standalone Python API or required server for reading. External model use, service fees and instruction safety are unverified. Reconsider only with an applicable grant.

## Existing evidence reused

- [Video Shotcraft and Activepieces](OSS_RANKS_47_TO_50_20261213.md) · `a05b9b1` Apache-2.0 manifest grouping ran previously. Keep absolute times and Factory hashes. `ddc7b18` MIT core with separate enterprise terms was source reviewed for `USE_AS_DRAFT`. Use an existing ShotPlan revision for the alternate.
- [OpenMontage](OSS_OVERNIGHT_20261213.md) · `816c0f8` AGPL timing test separated source spans from playback duration. Keep the existing renderer.
- [Postiz](CONNECTED_SOURCE_TRIALS.md) · `af3c046` AGPL external service check reached anonymous HTTP 401. A scheduling ID cannot verify a social post. [n8n](POPULAR_OSS_AUDIT_20261212.md) · `306b2f2` Sustainable Use and separate enterprise terms. Keep cancellation and recovery in our queue. No AGPL or restricted orchestration code imported.

## Offline examples and acceptance

[Three original Russian briefs](../../tools/oss-probes/monetization/examples.json) use [existing catalog cards](../../factory/backend/creative/catalog.json). Each shot uses the Factory-original planning card `recipe.image_video` with one exact prop reference and a static camera. No image-to-video provider was invoked. Each alternate changes only the opening dialogue. The [Wan scene contract](../../factory/backend/services/daily_comfy.py) requires a direct five-second shot, so all 15 three-second image briefs return ineligible via the status endpoint. The test verifies this before assembly. A GPU trial needs a distinct three-shot plan, an eligible owned PNG and explicit generation choices. The `hold` text is a human checklist outside the executable plan. The current software cannot certify legal ownership, labels, offer terms or claims.

| Brief | Current workflow and footage | Release prerequisites beyond the technical test |
| --- | --- | --- |
| VK/Ozon Affiliate Short | `workflow.wf_product_15s` · phone stand, viewing height, angle, cable, compare dimensions | Authenticated offer, permitted product images, substantiated properties, applicable disclosures and original destination. No fabricated discount or purchase link. |
| Daily Original Creator | `workflow.wf_tech_explainer_15s` · lamp, cube, shadow and a repeatable comparison | Confirm original demonstration, voice and music grants if used. Verify program-specific originality and AI rules before claiming eligibility. |
| Sponsor / Own Product | `workflow.wf_product_15s` · three tasks on a board, independent overlay at [6, 9) s | Confirm separately scoped artwork and placement, claims, disclosure and destination. Require a new check on a changed master. |

[End-to-end API test](../../tests/test_monetization_examples.py) uses a temporary account, five generated PNG fixtures, a fictional plan identity and the actual CPU worker. It verifies both compiled openings, preflights v1 after saving v2, checks provider `ffmpeg-local` and zero external cost, prepares Daily once, submits the same selection twice and gets the same job. The receipt binds ordered image digests, five consecutive three-second intervals, account and plan hash. Sponsor use of a character reference fails with `CUT_BANNER_CHARACTER_REFERENCE`. Missing rights confirmation fails with `WHOLE_RIGHTS_REQUIRED`. Only the original synthetic fixtures get a positive test rights declaration. The test fetches the exact Review MP4 and compares its digest with the ETag. No master approval or distribution occurs.

Implementation boundaries are [ShotPlan contracts](../../factory/backend/creative/contracts.py), [compiler](../../factory/backend/creative/compiler.py), [Daily preflight](../../factory/backend/services/daily_template.py), [local cut](../../factory/backend/creative/reference_cut.py), [assembly verification](../../factory/backend/services/daily_assembly.py) and [Review handoff](../../factory/backend/services/whole_review.py). The API probe exercises the existing path. It adds no UI, generative model or automatic legal gate.

**Prompt check.** The first test used the generic fictional person fixture with `recipe.video_shot`. Its face traits and a pose cue leaked into all 15 object briefs. This was a fixture mismatch. Replacing the default person with the subject name, empty traits and the existing image-based card removed those cues in all 15 saved prompts. Each now contains the matching reference digest. The three v2 opening prompts differ from v1 only in the intended line. No visual improvement is claimed from a prompt change in a local still edit.

**Windows observations.** Four tests passed in 143.24 s including the existing Daily template preflight regression. The 480×854 Daily edit uses 24 fps and 72 frames per scene. A separate local pass (3 tests in 113.32 s) substituted 15 original illustrated cards and one independent mark. All three Review downloads matched the recorded SHA-256 values below, H.264 1080×1920, 30 fps, 450 frames, 15 s. Each had one 15 s stereo AAC stream with decoded s16 peak zero by design. A 200×16 pixel sample at (320,164) in the sponsor master had area-average R > 170 and G > 95 only on frames 180–269. Five scene midpoints were inspected per file. These checks cover illustrative still edits. No AI visual quality, speech quality, conversion lift or earnings measured.

| Local illustrated fixture pass | Review SHA-256 |
| --- | --- |
| Affiliate | `136ba9e4cc7cdd523ec52fb1f9c5c79049c48b439ec3fe2f66a3fc49ac5742fc` |
| Creator | `495f89f1574b68a84bfff0b5e552160154e8a899cfd68ed77e561a443b7f7500` |
| Sponsor | `ce1fd11bf9bb8ccc80a9aafcae63408a9ef9ee52ca60e8bf456e6fddedde8aed` |

## Reproduce

From the repository root with the usual test environment and configured FFmpeg/ffprobe. Use a fresh pytest temporary directory. Each case emits its own receipt and MP4. The portable tests use color markers, so the local illustrated hashes above are run identifiers only.

```powershell
$env:FACTORY_REQUIRE_FFMPEG = '1'
python -m pytest -q tests/test_monetization_examples.py tests/test_daily_template_preflight.py
```

Optional [Python probes](../../tools/oss-probes/monetization/components.py) and [Node probes](../../tools/oss-probes/monetization/timing.mjs) require separately reviewed, unmodified LF source snapshots at the pinned SHAs. In a disposable, offline environment without credentials, set the path variables below to the extracted roots. Use Python 3.11.14 with the listed dependencies in isolation, `$vkWheels` pointing to the SDK dependency directory, and Node 24.14.1. Do not register any skills. These probes check source digests and run only selected components. Use OS isolation as well as the Python audit hook and Node VM.

```powershell
Set-Location tools/oss-probes/monetization
python -I -B components.py vinci "$vinci"
python -I -B components.py vk "$vk" "$vkWheels"
python -I -B components.py ogtr "$ogtr"
node --permission --allow-fs-read=. --allow-fs-read="$page" --allow-fs-read="$promo" timing.mjs "$page" "$promo"
```
