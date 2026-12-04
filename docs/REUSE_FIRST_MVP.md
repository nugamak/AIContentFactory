# Reuse-first connected MVP

## Owner direction, 4 December 2026

The owner prioritizes a usable AI Content Factory application: connect local or external AI tools, create daily scripts and avatars/videos, discover promising content, cut short videos from long recordings, add affiliate graphics, and publish through connected social accounts.

The owner's follow-up is explicit: "надо анализировать проверить oss проекты и взять от туда уже готовое решение". Continue the OSS portfolio audit to find and qualify ready solutions for these workflows. The audit is not cancelled. Broad enumeration is not a prerequisite for shipping a useful workflow.

Defer additional custom video-generation research, facial rig refinement, advanced camera experiments, neutral-gray/OpenEdit research and editable Blender/OTIO graphics unless a reproducible defect directly blocks an MVP workflow. Preserve all existing code, experiments, results and branches. A simple affiliate graphic in the final video is in scope; an independently editable motion-graphics subsystem is not required for it.

This decision changes product priorities. It does not claim that a new provider is installed, that an account is connected, or that a live publication/paid generation has been approved. The primary application chat remains the sole main integrator; the OSS chat owns source qualification and isolated implementation PRs.

## Baseline actually inspected

Factory baseline: [cb64d0642be6097b2b2cc5a7f988eb573ce831bf](https://github.com/nugamak/AIContentFactory/commit/cb64d0642be6097b2b2cc5a7f988eb573ce831bf). Its [post-merge CI](https://github.com/nugamak/AIContentFactory/actions/runs/47250292692) is successful. This is a source review and planning handoff, not a local Windows or account acceptance.

| Capability | Existing implementation | Gap to close |
|---|---|---|
| Long-video clips | Local ingest, ASR, candidate selection/ranking, previews, captions, FFmpeg and exact-master Review | One coherent operator flow; qualify improvements to selection/reframing on actual long footage. A file workflow does not imply live-stream capture or universal URL download. |
| Daily releases | Account profiles, dated briefs, local time, jobs, script proposals, assembly and Review | Connect the steps into a resumable script/voice/video/review/publication workflow. A Daily tick currently does not perform that entire chain. |
| AI connections | Existing text-provider contract, budgets and OpenAI-compatible HTTPS adapter | User-configurable local text, TTS/avatar/video connections, capability checks, remote job IDs and result import. Planning cards in creative/provider.py have inference UNAVAILABLE. |
| Publishing | Social Hub data model, schedule, publication state and mock adapters; separate YouTube upload and X pilot paths | The normal multi-platform Social Hub is MOCK_ONLY. Qualify an actual publisher backend and preserve exact artifact/account/rights binding. |
| Discovery | YouTube metadata API, search profiles, outlier/velocity ranking | Instagram discovery needs a defined authorized data source and actual capabilities. Discovery is not acquisition of reusable source media. |
| Affiliate graphics | Existing rendering primitives and branding configuration | Complete asset upload/template, timing, preview, final render and platform metadata. Branding.tsx still contains a schematic/demo path. |

Inspect the current versions before implementing:
[AI registry](../factory/backend/ai/registry.py),
[connections](../factory/backend/services/integrations_service.py),
[provider planning](../factory/backend/creative/provider.py),
[Daily](../factory/backend/services/social_daily.py),
[clip stages](../factory/backend/pipeline/stages.py),
[social adapters](../factory/backend/services/social_providers.py),
[discovery](../factory/backend/discovery/ranking.py),
[branding UI](../frontend/src/pages/Branding.tsx).

## Unattended operation after one-time setup

The owner's next clarification is that Factory should find videos, obtain them and produce clips automatically after the computer and profile are configured. Treat unattended operation as a release requirement. A permanent Codex conversation is not the application scheduler.

A saved account profile defines topics/language, allowed source channels or queries, acquisition permissions, clip length/count, caption and partner-graphic templates, destination accounts, cadence/time zone, disk limits and any already authorized spending limit. Discovery, acquisition and processing then run without per-video prompts. A blocked source or rejected candidate must not stop independent eligible work.

Qualify **yt-dlp** for supported recordings/playlists and **Streamlink** for supported live captures. Their existence does not prove that every source is downloadable. yt-dlp provides a download archive and partial-download continuation; Factory still owns the durable source/artifact/job/publication identities. Live recording needs a time/disk bound and cannot recover a missed interval unless a source recording or DVR is available. Preserve existing source-rights requirements.

Expose automatic processing and automatic publication as separate profile settings. Fully unattended publication requires an explicitly enabled account policy with eligible sources, output checks, destination and volume limits. Extend the current Review/publication contract deliberately: record a policy decision for the exact final master, account and policy version; do not fabricate a human approval or reuse an earlier master's APPROVED state. Re-rendering invalidates the previous decision. Items outside the policy enter an exceptions queue while eligible items continue. This describes the requested product capability; no live account, spending or publication is activated by this document.

The Windows runner must start through a configured startup mechanism, retain its queue across restarts, wait for the configured network connection, and resume interrupted work where the upstream supports it. Reconcile ambiguous external submission results before retrying. Enforce one active job per protected resource, bounded retries, disk retention and a visible Pause control. The local machine must be powered on and awake; 24/7 execution needs an always-on machine or an independently deployed runner.

Acceptance must demonstrate a new permitted source item being discovered, downloaded, clipped, rendered and evaluated through the normal application, followed by a repeat scan and an interruption/restart without duplicate outputs. Publication acceptance is separate for the selected destination and configured policy. Include a sustained scheduled run and at least one source failure that leaves the rest of the queue progressing. Report ordinary operation without manual clicks and the exact exceptional cases that still need owner action, such as renewed account consent.

Official acquisition references: [yt-dlp](https://github.com/yt-dlp/yt-dlp), [Streamlink capture options](https://streamlink.github.io/cli.html), [Streamlink Windows installation](https://streamlink.github.io/install.html). Documentation and the yt-dlp archive implementation were reviewed; a Windows download or live-recording acceptance has not been run in this pass.

## Three product workflows

### A. Long recording to publishable clips

Owned or otherwise authorized recording/import -> automatic transcription, meaningful candidate selection and vertical framing under the saved profile -> captions and optional partner graphic -> exact-master policy or human Review decision -> connected publisher -> external publication ID and URL. Operator correction is optional; candidates outside the configured policy enter the exceptions queue.

Qualify dialogue/interview and recorded-stream cases separately. Film excerpts require appropriate source rights; transcript-based selection alone is not demonstrated understanding of silent action. Live capture is a later input capability unless a ready component can pass the required bounded test.

### B. Daily original presenter

Account topic and schedule -> selected text provider -> script/shot plan -> selected voice and avatar/video provider -> existing assembly -> exact-master Review -> scheduled publication.

Keep one reusable avatar profile and voice per account. A ready local avatar or externally generated presenter clip is an acceptable first implementation. No additional custom teeth, tongue or 3D-engine work is required to prove this workflow.

### C. Discovery to permitted adaptation

Monitor configured sources/professional accounts/hashtags -> retain links, author, timestamps and available metrics -> rank candidates with an explanation -> either use the reference for an original script or attach an authorized original file -> clips/branding/review/publication.

A discovered link, downloadable URL and commercially reusable asset are different states. Preserve existing source attestation and rights gates. Support files provided by the owner/partner when a platform does not expose a usable source download.

## Ready-solution qualification queue

These are candidates with stated evidence, not adopted production dependencies. Compare each with the already working Factory implementation. Prefer an existing service API, CLI or bounded module over rebuilding its engine.

| Need | First candidates | Evidence checked in this pass | Next practical gate |
|---|---|---|---|
| Automatic source acquisition | yt-dlp; existing Discovery for candidate selection | Official download/archive/resume and Windows documentation; selected archive implementation | One permitted source -> new item -> complete local file with provenance; repeat scan and interrupted download without duplicate ingestion |
| Live-stream input | Streamlink | Official capture/wait/duration and Windows documentation | One permitted supported stream, bounded recording, playable file, orderly handoff and explicit treatment of unavailable intervals |
| Multi-platform publishing | Postiz; existing native YouTube/X paths as comparison | Selected current Postiz public API controller, post service, Instagram providers and settings DTO; official scheduling/media/self-host documentation | One pinned deployment, connected target account, media upload, draft, scheduled approved publication, returned platform ID/URL, interrupted-response recovery without duplicate publication |
| Better clips and vertical framing | OpenShorts plus existing Factory S1 | Current selection, reframing and LLM adapter source; root and cloud licenses | Compare the existing S1 result and selected ready component on the same permitted interview and stream recording. Adopt only the needed improvement or a supported service boundary. |
| Local generation | ComfyUI; Freefield workflow manifests as secondary candidates | ComfyUI server API; existing Factory inventory for Freefield | One pinned graph, supported local models/nodes, a real scene result, persisted prompt ID and recovery after interrupted waiting; measure the owner's GPU use |
| Local text | Ollama/OpenAI-compatible server; existing Factory adapter | Official compatibility docs and OpenShorts local-LLM adapter source | Configure endpoint/model in UI; validate a real Russian script against Factory schema; no automatic switch to a billable provider |
| Talking avatar | Exact lipku/LiveTalking; existing local Factory path; optional external avatar service | Selected LiveTalking API/registry documentation and prior inventory evidence | Own or permitted identity/weights, one session, audio input, complete 5/15-second MP4, duration/end-of-speech and resource checks |
| Reference breakdown | Exact JuneYaooo/rea-video | Current project docs and existing pinned inventory | Demonstrate a useful shot breakdown that can populate the existing brief; do not make a new video engine |
| Partner graphic | Existing FFmpeg-based renderer and a ready template/filter where needed | Existing Factory rendering and branding paths | Own PNG/text asset, position/scale/time interval, subtitle-safe placement, exact final master and required publisher disclosure fields |

### Postiz source evidence and adoption boundaries

Pinned source inspected: [af3c04653f56898080cd530033bc5c4f1a64d443](https://github.com/gitroomhq/postiz-app/tree/af3c04653f56898080cd530033bc5c4f1a64d443).

- [Public API controller](https://github.com/gitroomhq/postiz-app/blob/af3c04653f56898080cd530033bc5c4f1a64d443/apps/backend/src/public-api/routes/v1/public.integrations.controller.ts): upload, posts, integrations and media status; organization-scoped service calls. Public post creation removes per-channel date/automationId and uses one request date.
- [Post service](https://github.com/gitroomhq/postiz-app/blob/af3c04653f56898080cd530033bc5c4f1a64d443/libraries/nestjs-libraries/src/database/prisma/posts/posts.service.ts): creates/updates posts, initiates a workflow and returns postId/integration. An accepted request is not proof of completed publication.
- [Instagram provider](https://github.com/gitroomhq/postiz-app/blob/af3c04653f56898080cd530033bc5c4f1a64d443/libraries/nestjs-libraries/src/integrations/social/instagram.provider.ts): container creation, processing checks, finalization and reconciliation of already-published containers.
- [Instagram DTO](https://github.com/gitroomhq/postiz-app/blob/af3c04653f56898080cd530033bc5c4f1a64d443/libraries/nestjs-libraries/src/dtos/posts/providers-settings/instagram.dto.ts): AI-label settings exist; a paid-partnership/sponsor field was not found in this inspected DTO/provider. Qualify that specific path for affiliate output; do not infer that Meta itself lacks such an API.
- AGPL-3.0 source; service, dependencies, platform credentials and media have separate terms. Prefer a separately managed publisher service when that meets requirements. That boundary does not waive applicable license obligations.

Use a single publication schedule authority per destination. If Postiz owns scheduling, Factory stores its job/post identity and reconciles outcomes; it must not independently send the same release through a native publisher. A timeout after submission must trigger reconciliation before another create call. Do not assume HTTP idempotency without a tested contract.

Official [API overview](https://docs.postiz.com/public-api/introduction), [create/schedule post](https://docs.postiz.com/public-api/posts/create), [provider setup](https://docs.postiz.com/self-host/providers/overview). Self-hosting generally requires developer-app credentials for the targeted networks. It does not remove OAuth, platform review or account eligibility.

### OpenShorts source evidence and adoption boundaries

Pinned source inspected: [ef99346820be1e72b29b35e3be23406a7e9bc015](https://github.com/mutonby/openshorts/tree/ef99346820be1e72b29b35e3be23406a7e9bc015).

- [clip_selection.py](https://github.com/mutonby/openshorts/blob/ef99346820be1e72b29b35e3be23406a7e9bc015/clip_selection.py): transcript windows, shortlist/detail planning, global score selection, overlap deduplication and word-boundary snapping.
- [reframe_v2.py](https://github.com/mutonby/openshorts/blob/ef99346820be1e72b29b35e3be23406a7e9bc015/reframe_v2.py): delivery geometry, scene ranges, crop overrides, trajectory analysis and render entry point.
- [llm_backend.py](https://github.com/mutonby/openshorts/blob/ef99346820be1e72b29b35e3be23406a7e9bc015/llm_backend.py): configurable OpenAI-compatible base URL/model, structured-response attempts and schema validation. Factory already has provider, budget, retry and secret handling; retain those contracts when adapting a component.
- [Root MIT license](https://github.com/mutonby/openshorts/blob/ef99346820be1e72b29b35e3be23406a7e9bc015/LICENSE) and [separate cloud license](https://github.com/mutonby/openshorts/blob/ef99346820be1e72b29b35e3be23406a7e9bc015/cloud/LICENSE) were read. Do not assume cloud/ shares the root terms.
- This pass inspected source. It did not execute the full current application, run its models or demonstrate its results on the owner's recordings. Preserve the earlier, narrower Factory component evidence under its original revision.

## Connection behavior required in Factory

Expose three truthful connection types:

1. Local executor: an explicitly configured local server/CLI, tested capabilities and model/workflow profile.
2. External API: provider credentials, supported operations, cost/budget visibility, persisted remote job ID and result retrieval.
3. Website import: export prompt/reference/parameters and attach the returned file to its exact scene/take when no supported automated API is available. Label this as a manual stage.

Support a real connection check, unsupported-capability errors, cancellation where the backend supports it, timeouts, restart recovery and stable artifact provenance. A saved key or successful health request alone does not qualify video generation.

Keep the existing account model, queue/workers, artifact storage, immutable edits and Review. New code should usually be an adapter, a small validated transformation and necessary UI wiring. A new complete workflow engine is not an MVP prerequisite. Evaluate n8n only for a specific missing connector and its exact distribution terms.

Website subscriptions and API billing are not interchangeable. Do not infer access or credits from a known website subscription. Heavy models/nodes and external services need their own runtime and cost evidence.

## Social discovery, repost and promotion boundaries

- Instagram professional-account publishing and discovery have separate capabilities. Business Discovery covers professional accounts; hashtag discovery has permissions and bounded query limits. Do not advertise unrestricted access to every viral Reel.
- Meta can omit media_url for licensed/copyrighted audio and other owners' Reels with downloads disabled. Preserve the reference and a truthful acquisition state.
- A partner banner is part of the rendered artifact; required AI/promotional/partnership disclosure is platform metadata. Validate both. Current Meta publishing documentation exposes partnership parameters for specified login paths; the inspected Postiz DTO needs a concrete compatibility check.
- Different TikTok API products have different intended uses and access. Qualify the selected direct-post/business/provider route instead of promising all managed accounts can use any uploader.
- Engineering delegation does not transfer an existing approval to a different master or provide OAuth consent. Schedule only the exact authorized release under the product's publication settings.

Sources checked on 4 December 2026:
[Meta publishing](https://developers.facebook.com/documentation/instagram-platform/content-publishing),
[Unified Login](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-unified-login),
[Business Discovery](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-facebook-login/business-discovery),
[Hashtag Search](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-facebook-login/hashtag-search),
[TikTok Direct Post guidelines](https://developers.tiktok.com/docs/en/content-sharing-guidelines),
[YouTube upload](https://developers.google.com/youtube/data/reference/rest/v3/videos/insert),
[YouTube revision history](https://developers.google.com/youtube/data/revision_history),
[ComfyUI API](https://docs.comfy.org/development/comfyui-server/comms_routes),
[Ollama compatibility](https://docs.ollama.com/api/openai-compatibility),
[LiveTalking API](https://github.com/lipku/LiveTalking/blob/main/docs/api.md).

## Execution order and ownership

### Primary application chat

Own the integrated operator workflows, connection UI, production configuration, existing queue/Review/publication contracts and all main merges. Consume qualified OSS PRs. First close the shortest real path from an existing approved clip to a target social destination and a repeatable clip-to-master workflow. Build the daily presenter path on the same artifacts and publisher.

Do not independently repeat the whole OSS audit. Record concrete integration gaps and let the OSS chat qualify the relevant ready component. A platform/source may be blocked while another workflow progresses.

### OSS chat

Continue examining the entire supplied portfolio, with the connected MVP tasks first. For each gap compare existing Factory behavior with a small set of plausible ready solutions, inspect the actual module/API, verify terms and perform a representative bounded trial. Prefer integration of a ready solution; explain a fresh implementation with concrete incompatibility or missing capability.

Produce a decision per relevant feature: adopt service, adapt bounded module, keep existing implementation, defer with reason, or exact external blocker. Open a small implementation PR with source revision, real result, limitations and the path to the user-facing workflow. Do not run every irrelevant repository to increase a counter. Do not stop at a README-only list.

### Milestone evidence

- Connection: one configured provider completes an actual permitted task and the returned media is attached to the right account/scene.
- Clips: representative long recording -> several usable vertical candidates -> captions/partner graphic -> reviewed final master through the normal UI.
- Presenter: saved avatar/voice/topic -> generated script and complete video -> same Review/publisher path.
- Publication: a configured target returns its real platform ID/URL and schedule result; restart/ambiguous response does not create a duplicate. Mock, dry-run, draft, uploaded-private and published are reported separately.
- Discovery: one real source returns traceable candidates and their available metrics; imported lists/files remain clearly labeled.
- Operations: saved configuration survives restart; the UI exposes actionable failures and the actual external-access steps remaining.

Start with one account and one verified destination to exercise the shared path, then prove the owner's intended YouTube/Instagram scenarios and expand the same pipeline to the account portfolio. Do not present one-channel acceptance as completion of all networks.

The new plan is ready for engineering execution. Real provider runtime, Windows/GPU suitability, account connection and publishing acceptance remain work to perform, not results of this document.
