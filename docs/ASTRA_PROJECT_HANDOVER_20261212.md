# AI Content Factory | Engineering handover | 2026-12-12

## 1. Executive summary

Snapshot [dae6cac](https://github.com/nugamak/AIContentFactory/commit/dae6cac452aa339ed58f2d700b2f48e408e2bcc2) after #154 → #156. [CI #342](https://github.com/nugamak/AIContentFactory/actions/runs/48967224101): Windows 2890 passed / 21 skipped, Ubuntu 2887 / 24, Web 224 passed. This is a tested integration base, not production acceptance. The primary application chat owns main; OSS and design submit their own PRs per [AGENTS](../AGENTS.md) and [decisions](DECISIONS.md). No parallel merge chains.

Inventory at inspection: 18 repositories, 37 worktrees, seven with 86 pending paths (27 untracked), no staged changes. This excludes the newly created isolated handover checkout. 65 open PRs, 47 heads already ancestors of main: skip reapplication, do not mass close. 18 other heads require individual evaluation; #68 is off-stack. Detailed refs retained locally in git1212.md (SHA-256 a5c3c45b9ce95d8917d1f38e102d55e1f95b18b8c20f0134e5ea6411f91de6f2); local paths stay private.

[161](https://github.com/nugamak/AIContentFactory/pull/161) b0a2f8d706e97384559e239c0f7c16c08425d3bb [343](https://github.com/nugamak/AIContentFactory/actions/runs/48970699634) and [162](https://github.com/nugamak/AIContentFactory/pull/162) e51bbea5e27dbd2bce3cd9b9027b86d272dfc892 [344](https://github.com/nugamak/AIContentFactory/actions/runs/48972042771): separate green candidates on this base (2891 Windows / 2888 Ubuntu each; Web 225 / 224). Eight shared paths. Recompute the second tree after the first lands; require CI for that combination. Neither individual result covers it.

### Integration follow-up

- [#161](https://github.com/nugamak/AIContentFactory/pull/161) reached [main 107e109](https://github.com/nugamak/AIContentFactory/commit/107e1097a77055049b070157917f748af809de00) with exactly tree `b627ad16f313ced48588d9b0b2d7119a92b6bcdc` from the three #343 jobs. [Post-merge #346](https://github.com/nugamak/AIContentFactory/actions/runs/48981183189) is separate evidence.
- [#164](https://github.com/nugamak/AIContentFactory/pull/164) preserves #162 on top of that main, without changing its source branch. Candidate `e060d33536fba6ce6605d33cb5e2b92f9e3b7ff0`, tree `8f7b8513d8242e27c8ae38134e6bb2b7af1798c9`. Ten files relative to 107e109, matching the original zero-context stable patch ID. [Combined CI](https://github.com/nugamak/AIContentFactory/actions/runs/48981537626) is the relevant gate. Integration order is #161, #162 via #164, then #163. Do not apply a second copy.
- **Windows integration check on e060d33.** 20 passed and two missing-dependency skips in `test_daily_assembly.py` and `test_creative_reference_cut.py`. The locked editing extra in a separate environment ran all three portable project tests successfully, including both skips. One test overlaps. The real FFmpeg checks cover layer timing, alpha, audio equality, artifact integrity and grant withdrawal. TypeScript, Vite and four Edge fixtures passed in `daily-{approved-episode,clipping-guidance,layer-edit}.spec.ts`. Browser requests in those fixtures do not establish live service delivery.
- **Provider help.** [#163](https://github.com/nugamak/AIContentFactory/pull/163) includes [f8da926](https://github.com/nugamak/AIContentFactory/commit/f8da92651463c699ba3b0ff1db45d92d9b2e4fe0). Two new regression cases failed on baseline. All four provider checks and three adjacent checks passed locally after the change. Dismiss and Escape restore focus from inside the popover. RU and EN fit at 320, 390, 768 and 1440 px. This is connection guidance only.

## 2. Delivered

See A–I below for implementation evidence. Owner acceptance for S2.2B and S2.3 is recorded separately from local S3 engineering checkpoints. Narrator: owner heard four complete outcomes once each; independent audio partial. Daily with approved inputs reached a real 15 s Review master on ab35ac5 (#155); the design chat also recovered from an overlong recording. No human approval inferred. The source checks below are not new media runs.

## 3. Partial

Existing scene takes and recorded lines can be assembled without a fresh model call. This does not certify arbitrary unattended generation. Local Mark produces stylized animation. Separate platform pilots do not make six production destinations. The PNG layout and sound package in #161 and #162 are candidate features until integrated. The reported Audacity import is author evidence.

## 4. Missing evidence and gaps

No end-to-end live distribution acceptance, universal BYOK capability, unrestricted source ingestion, photorealistic identity guarantee or complete timeline editor is claimed. Verify recovery across real Windows sign-in and repeated GPU contention before advertising unattended service. See [reuse priorities](REUSE_FIRST_MVP.md), [task list](TASKS.md), [OSS state](oss/AUTONOMOUS_STATE.md) and [backlog](oss/AUTONOMOUS_OSS_BACKLOG.md); roadmap entries alone are not implemented features.

## 5. Environment

Available agent registry lists gpt-6.3-astra (low, medium default, high, xhigh, max, ultra). Active model and effort are not established by registry presence. No settings switch. REA 6.7.0 REGISTERED / EXECUTED: binary_session idle, no target, 207 tools; Ghidra/JEB/ADB unavailable. GitHub public reads VERIFIED, gh absent. Figma authentication and component token reads VERIFIED below. Windows Node 24.14.1, Edge Playwright, TypeScript build and isolated FastAPI/SQLite EXECUTED. Ubuntu evidence here is hosted unless explicitly labelled. gstack pilot review/qa-only discovered in isolated app-server; startup hooks executed, active Desktop proxy BLOCKED (10050), browse timed out; use Playwright. No second-model service. Gitingest/GitDiagram not relied on. Local evidence remains outside Git.

### Tool qualification on Windows

| Surface | Operation and status | Limit |
|---|---|---|
| Desktop 26.1209.2770.0, bundled CLI 0.177.1 | INSTALLED. Separate app-server `skills/list` EXECUTED and VERIFIED for the integration checkout. 980 records, 978 enabled, 918 distinct enabled names, 45 repeated names. Both UI UX Pro Max copies disabled. | Live control socket BLOCKED with Windows error 10050. Standalone discovery does not prove a running chat loaded every skill. One invalid YAML entry in swarmvault. No global repair. |
| Skills and extensions | FastAPI, Playwright CLI, OpenAI docs and Superpowers REGISTERED in the separate catalog. gstack absent there. GitHub plugin VERIFIED for PRs, logs, threads and a head-guarded merge. REA VERIFIED only for idle session identity and catalog. | Gitingest and GitDiagram absent from the queried skill list and command path. Context7 REGISTERED, no unresolved library contract required a call. No external reviewer or model service invoked. |
| Figma | VERIFIED through authenticated whoami (Full seat present) and read-only component node 6:2. All 15 returned hex variables match `tokens.css`, including control boundary and focus. | Variable reads for product 7:2 and landing 8:2 returned errors. Full layout parity remains unverified. No file edits. |
| Python | VERIFIED on 3.11.14, FastAPI 0.141.1, SQLAlchemy 2.1.1, Alembic 1.20.0, pytest 9.1.1. New temporary SQLite database migrated and seeded. | TestClient emitted a Starlette HTTPX deprecation warning in the isolated editing environment. |
| Browser | VERIFIED local project Playwright 1.63.0 with Edge, Vite 8.3.1 production build and TypeScript. | The standalone playwright-cli executable was absent from PATH. The project runner worked. |
| Hardware and generation | See section F for hardware identification and hash verification. | Installed files and a simulated request do not demonstrate fresh inference. |

## 6. Safety and reliability

Keep account and rights validation at use, exact version and digest at approval, durable job identity before polling, fenced workers and shared GPU coordination. Unknown paid or publish outcomes require reconciliation, never speculative resubmission. Run restore drills only on copies. No tokens, personal media or machine paths in this report. Engineering authorization does not cover master decisions, real posts or spending.

### Restore drill on e060d33

A disposable Windows profile assembled a 15-second synthetic Daily project with a timed partner banner, middle captions and a WAV on the second shot. The CPU worker rendered a Review master. With workers stopped, `backup_sqlite` captured the database. A separate data directory opened the copy, passed SQLite integrity and foreign key checks and returned the identical editing ZIP, including the WAV at 5 seconds. Requesting the Review master correctly returned 404 until the matching `media` directory was restored. With media in place, the original and restored master were byte-identical. Another account received 404 for both resources. Replaying the assembly kept all three queue records and created no decision.

| Object | SHA-256 from this run |
|---|---|
| Assembly | `da4c1e0b688341444f65d41b34f3fd4e2e85809717720f5817e38d7567d5d18c` |
| Review master | `93981f6f78e3f1d7cc62db58118c5662e3a3ecc6004db9b9e4f7e32dc66f267b` |
| Editing ZIP | `58e9a7e4c9149de48f4200657a594ee8e15f7aa860a580e851a0b4f5a5db3a23` |

For recovery, preserve a consistent database and media snapshot together. Verify offline on a copy before enabling scheduling. Reconcile any outstanding external operations against provider records before dispatch. The check covered one synthetic project on the same host. It did not test a different PC, a real account credential migration or a live upload.

### Scheduled recovery drill on e060d33

Windows, two seeded accounts, two scheduled days each. Real SQLite, queue leases, isolated OS GPU mutex, FFmpeg video checks, assembly and Review rendering. The drill advanced the schedule clock, supplied fixed script proposals and synthetic WAVs, and replaced ComfyUI and VRAM telemetry with controlled fixtures. It interrupted the handler immediately after the first accepted prompt on each day and reopened database connections. The two competing lock acquisitions were refused. Twelve unique prompt submissions yielded four account-correct Review masters. Both accounts retained two episodes after reopening FastAPI. No Review decision was recorded.

The first harness used a scene ID on the wrong representation. The corrected harness uses Factory's own dialogue mapping. Local evidence scripts, SHA-256: restore `29b3a5227b57b887a4f4c07bcc962bfd73dc3e10d33857139a188d4390d71b75`, schedule `51f9ea9bf4511332a58f17925b2487c846b18a349533524aea3924f1c426c524`. This is a controlled integration check. Real model throughput, forced OS process termination, Windows sign-in and physical GPU contention remain open.

## 7. User journeys

| Journey | Strongest evidence | Gate remaining |
|---|---|---|
| Daily → Review | Local real media, Edge, three approved takes and WAVs | Human decision for that exact output |
| Long → shorts → Review | Implemented, automated tests and earlier local evidence | Qualify new material and overlapping speech separately |
| BYOK → generation → Review | Provider UI and selected adapters | Qualify each endpoint, model, cost and rights |
| Review → publish | Exact approval checks and rehearsals | Live credentials, limits and explicit release |
| Daily schedule | Persistent orchestration | Reboot and multi-cycle evidence on target machine |

## 8. Owner actions

None for local engineering. Keep real X publication deferred. Only when requested: choose a rights-cleared master, authorize the account, exact text, target and cost ceiling. Never send secrets in chat. Approve video separately in Review.

## 9. Ordered work

| Priority | Owner | Dependency and exit test |
|---|---|---|
| P0 | Primary | Providers help: reproduce clipping and focus loss, verify RU/EN keyboard and viewport bounds at 320/390/768/1440, adjacent dismissal tests and build. |
| P0 | Primary + OSS | Integrate Daily layers then sound export only on exact green trees; verify one overlay, immutable source, denied revoked grants and byte-identical WAVs. |
| P1 | Primary + design | Two accounts, one GPU, restart during submitted work; require one take per intent and account-correct Review links across scheduled cycles. |
| P1 | Primary | Offline restore on clean profile, verify matching artifact hashes and no automatic publication. |
| P2 | OSS + design | Evaluate dialogue-aware framing against labelled overlaps before exposing a preset. |

## 10. Closed beta

Start with isolated Windows profiles, two test accounts, a cleared source and approved scene inputs. Use local execution and rehearsal destinations only. Exercise onboarding, generation or import, one revision, failure recovery and Review. Capture elapsed time, memory, failed jobs, duplicate counts and output hashes. Stop rollout for cross-account exposure, duplicate work, lost edits, broken restore or approval mismatch. Expand only after exact hosted CI and operator walkthrough. Keep live publishing outside this beta.

## Technical evidence A–I

A–E inspected on ab35ac5; later Review warning and research changes must be distinguished from the earlier media evidence. F–I checked on dae6cac. Interpret source observations as implementation only unless execution is explicitly cited.

### Evidence appendix A–E

**Scope.** The integrator checkout initially held `ed9787d` over #145. This inspection also used the clean local Studio checkout pinned at [ab35ac5, #155](https://github.com/nugamak/AIContentFactory/commit/ab35ac5460f33f7a17735f7cab6feae791acfeec), including [#128](https://github.com/nugamak/AIContentFactory/pull/128), [#149](https://github.com/nugamak/AIContentFactory/pull/149) and [#151](https://github.com/nugamak/AIContentFactory/pull/151). Paths below refer to that snapshot unless a separate PR is identified. Benchmarks and PR handoffs describe earlier runs. Named tests identify inspected coverage. Fresh execution is reported separately. Neither rendering nor playback constitutes owner acceptance.

#### A. Local application and recovery

- **Code and test inspection.** `factory.cmd` runs the locked uv project. `factory/cli.py` separates initialization, API service and worker supervision. SQLAlchemy uses SQLite and Alembic migrations through `0024_daily_automation.py` at this snapshot. `factory/backend/database/migrate.py` takes a consistent online SQLite backup before upgrading a database behind head when paths are supplied. `tests/test_database.py` covers migration, timestamp collisions, invalid backups and frozen account settings. The backup excludes separate media files. A clean-machine restore drill must verify the database, media, model prerequisites and approved artifact hashes together.
- **Code.** FastAPI registers `api/security.py::require_ui_request` in `factory/backend/api/app.py`. Local mutations require a custom header and check a supplied origin against loopback ports. ContentAccount scopes records, grants and artifacts. This assumes a trusted local operator. The inspected controls provide no multi-user login or per-user authorization boundary. Keep the service local.
- **Code and test inspection.** `factory/backend/jobs/queue.py` and `workers/supervisor.py` run CPU, NET, PUB and AI pools with an on-demand GPU slot. `workers/gpu_lock.py`, `jobobject.py`, `recovery.py` and `core/atomic.py` cover Windows mutexes, process identity, heartbeat, child cleanup, expired leases, temporary files and validated replacement. See `tests/test_queue.py`, `test_gpu_lock.py`, `test_workers.py`, `test_atomic_and_process.py`. A supported schedule depends on the running supervisor. `services/social_daily.py::tick` handles its scheduled occurrence and picks the next future tick after downtime. This does not establish Windows auto-start, continuous operation across sleep, backfill of every missed date or autonomous release.

#### B. Original episodes

- **Code.** The Creative Library stores versioned character identity, references, consent, rig, voice and shot directions in `factory/backend/creative/{contracts,models}.py` and `frontend/src/creative/CreativeLibrary.tsx`. Plan schema flexibility exceeds executor support. The scheduled text profile in `services/daily_episode.py::_preflight` accepts Russian vertical 9:16, one character, a configured pinned Piper voice and three direct five-second shots without references. The coordinator freezes the proposed script, submits local ComfyUI shots, prepares dialogue, assembles and requests an exact Review master. `daily_comfy.py` targets a Wan 144×256 preview. Its stored attempt ID allows reconciliation after a lost response. An unreachable dedicated service can leave the task waiting. Use a deliberate new revision for another generation.
- **Prior component and browser run.** [ComfyUI evidence](oss/COMFY_SHOT.md) records a real RTX 3060 five-second, 25-frame shot recovered by ID. The 15-second Review trial combined one moving take with two stills. It establishes a preview path. Character consistency, three newly generated production shots on a schedule and arbitrary external executors require separate acceptance. Exported requests and imported takes involve an operator.
- **Code and test inspection.** [#151](https://github.com/nugamak/AIContentFactory/pull/151) adds a separate one-off `approved-episode` path. `services/daily_episode.py::start_approved` and `daily_assembly.py::_check_approved` bind the prepared entry, all scene IDs, granted takes, recorded lines and saved captions. Replaying the same request reuses the jobs. Terminal assembly recovery uses manual correction and handoff. The application compares saved captions with supplied metadata. Independent listening or transcription still matters for the WAV content. See `tests/test_daily_episode.py`, `test_daily_comfy.py`, `test_daily_assembly.py` and the mocked browser fixture `frontend/e2e/daily-approved-episode.spec.ts`.
- **Prior live browser run plus fresh local hash check.** The design team recorded master `01M9MJJBC9V5TMHQ2TFQCDYYEB` on #155 using three approved RTX takes and three WAVs. Local receipts in `data/studio-design/data/mira-main-145/review-approved-main-155/{verified,media-check}.json` record 1080×1920, 450 frames, 15 seconds, H.264/AAC, three matching spoken lines and no Review decision. A fresh SHA-256 of `mira-workbench-review.mp4` matched `d22587b9bde10a97e614b30172d7ebbdd893f8bb160b44b3440b71e8a575e28d`. The design handoff also records recovery after a six-second WAV exceeded a five-second scene. This path reuses supplied inputs and bypasses script and scene generation.

#### C. Long recordings to Shorts

- **Code.** `factory/backend/api/routes/pipeline_runs.py` accepts a file and rights attestation. S1 pins ASR and selection settings, runs faster-whisper, scores transcript windows, ranks candidates and fans out previews and QA through `pipeline/{activation,transcribe,select,rank,preview,quality}.py`. The API permits a request for three to five candidates. Fewer eligible picks can survive. Ranking uses local features. It offers suggestions without guaranteeing editorial quality or popularity.
- **Prior local and browser runs.** [Purffle adaptation and receipt](oss/PURFFLE_SHORTS_20261211.md), integrated through #149 at `8209574`, recorded 254-second RU and 240-second EN sources, five suggestions per language, four 1080×1920 masters and retimed SRT downloads. At 15 sampled joins audio and picture offsets measured zero samples and zero frames. End-of-stream differences reached 63.3 ms. One interrupted worker reused the committed master on attempt two. Reproduction requires actual recordings in `frontend/review-e2e/shorts-from-recordings.spec.ts`. Ordinary fixture CI cannot substitute for them.
- **Scope.** Factory adapted internal pause shortening and common A/V/caption timing from MIT purffle-shorts. It retained its own selection and FFmpeg path. `review/pause_cuts.py` protects recognized words and reported speech gaps. Missing or overlapping speech warrants listening at the cuts. See `tests/test_review_pause_cuts.py`. [OpenShorts](oss/OPENSHORTS_REVIEW.md) contributed static enlarged foreground framing alongside centre crop and full-width fit/blur. The 59:56 trial reused an existing transcript. It did not demonstrate active-speaker tracking. Music preferences in a storyboard do not mix a music bed. The inspected clip edit schema has no independent music track or timed partner PNG. Daily has a separate banner path.

#### D. Editing and exports

- **Code and prior local evidence.** `frontend/src/pages/DailyAssembly.tsx`, `services/take_cache.py` and `creative/reference_cut.py` support per-scene take selection, licensed timed graphics, recorded dialogue and reusing verified segments. The existing `edit-source.zip` provides assembled picture and receipt. Optional `creative/edit_timeline.py` exports OTIOZ with cuts in a flattened picture track and a continuous audio mix. Review supports word boundaries, framing, caption corrections, saved versions, render and playback. [OpenEdit](OPENEDIT_REVIEW.md) is optional for captioned clips up to 30 seconds with a pinned local runtime. [Subtitle checks](oss/EDIT_COMPONENT_REFRESH.md) distinguish saved SRT versions from unsaved edits. [fframes](oss/FFRAMES_PAIRED_20261211.md) remains a benchmark. FFmpeg stays the standard compositor.
- **Separately reported PRs.** The OSS handoff for [#161](https://github.com/nugamak/AIContentFactory/pull/161) describes the Kanvis-inspired restoration of a saved Daily cut, moving a PNG while preserving duration, changing maximum width and subtitle position, discarding unsaved changes and rendering a new source. [#162](https://github.com/nugamak/AIContentFactory/pull/162) describes a separate ZIP with original WAVs, offsets, exact MP4, receipt and Audacity LOF. The timing move and stereo export were performed in Audacity. Both results require the current integration status in the PR inventory. These changes alone do not establish a general multitrack editor, arbitrary layer trimming, project-wide Undo/Redo or round-trip import. Verify a reopened edit against its own downloaded MP4 and the exact Review source after integration.

#### E. Exact Review and rights

- **Code and test inspection.** `factory/backend/review/{editdoc,service,master,render}.py`, `services/{source_rights,whole_review,publications}.py` and `frontend/src/pages/Review.tsx` distinguish suggestion preview, immutable edit, validated master and human decision. Approval pins the edit payload, artifact and digest. Reject and clear are explicit decisions. Changing versions requires evaluating the current version. Recovery can reuse a matching intact master. Damaged bytes require recovery and fresh approval. Readiness rechecks current rights, scope, edit, QA and file digest before confirming the binding in a fresh database snapshot. See `tests/test_s2_approval.py`, `test_whole_review.py` and `test_s3_publication_readiness.py` for concurrent changes, corruption, stale/foreign masters and revocation.
- **Release boundary.** Creative approval can coexist with UNKNOWN rights. Publication remains blocked. In the inspected snapshot `review/service.py::_publication_inputs` explicitly rejects whole compositions with `WHOLE_PUBLICATION_UNAVAILABLE` outside Social mock. Even an approved whole Daily master therefore stops at local Review for real delivery. A real destination needs a separately tested path preserving source grants, exact approval, digest, revocation and interruption recovery.


#### F. Providers, AnyModel and local AI

**Evidence boundary.** GitHub `main` was `dae6cac452aa339ed58f2d700b2f48e408e2bcc2`. The [comparison from the inspected Studio checkout](https://github.com/nugamak/AIContentFactory/compare/ab35ac5460f33f7a17735f7cab6feae791acfeec...dae6cac452aa339ed58f2d700b2f48e408e2bcc2) shows no changes to the provider, publication, Discovery or shell files below. The newer Review warning was checked directly at the target revision. Paths are relative to the project root.

- **Cloud chat is implemented and gated.** `configs/ai_routing.toml` assigns seven roles to AnyModel and provides a separate opt-in mock. `factory/backend/ai/{registry,providers,budget}.py` implement provider instances, authenticated OpenAI-compatible `/chat/completions`, structured replies and budget reservations. With shipped settings, paid AI starts disabled with zero caps and the seven paid catalog entries lack prices. A credential alone cannot authorize inference. The operator needs a valid route, price, permission and adequate caps. No key, credit or hosted response was tested here.
- **Connection controls have distinct limits.** `frontend/src/pages/Providers.tsx` exposes roles, budgets and manual model listing. `factory/backend/services/integrations_service.py` queries AnyModel `/models` or loopback Ollama `/api/tags` on demand. A listing proves metadata access only. The five routing preferences persist, but `local_configured` remains false and direct-provider cards are disabled. `factory/backend/creative/provider.py` marks Seedance and Dreamina planning profiles `UNAVAILABLE` for inference.
- **Local Daily has its own execution path.** `factory/backend/creative/local_script.py` and `factory/backend/services/daily_{episode,comfy}.py` cover a constrained Russian script, three five-second Wan previews (144 × 256, 5 fps), Piper dialogue and assembly into Review. The approved-input route reuses pinned takes and WAVs without generating new scenes. An exported master’s resolution does not establish a model’s native resolution.
- **Machine checks on 12 December.** `nvidia-smi` reported RTX 3060 Laptop, 6,144 MiB and driver 621.47. SHA-256 for the installed 4,669,552,000-byte Qwen3 8B GGUF, llama.cpp 2.42.0 server and implementation DLL matched all three pins in `local_script.py`. Located the 14B GGUF, Whisper small/turbo weights, Piper executable and Denis/Joe voices, ComfyUI tree, VACE/UMT5 GGUFs and Wan VAE. File presence alone leaves service readiness and GPU handoff unverified in this pass.
- **Existing output independently checked.** In `%USERPROFILE%/AIContentFactory/data/studio-design/data/mira-main-145/review-approved-main-155/`, `browser.json` records three take and three voice hashes. `media-check.json` identifies master `01M9MJJBC9V5TMHQ2TFQCDYYEB` from `ab35ac5`. Recomputed SHA-256 of `mira-workbench-review.mp4` was `d22587b9bde10a97e614b30172d7ebbdd893f8bb160b44b3440b71e8a575e28d`. Fresh FFprobe confirmed H.264, 1080 × 1920, 450 frames, AAC and 15 seconds. This is prior approved-input assembly evidence. No fresh generation, Review decision or upload was performed.

#### G. Social connections and publication

`factory/backend/api/routes/social.py` restricts mutations to local operations and in-process simulations. `factory/backend/services/social_{hub,capabilities,providers}.py` implement destination validation, templates, scheduling, account-bound master/decision/rights checks and mock receipts. All six policies return `MOCK_ONLY`. The stricter local MP4/H.264/AAC, 16 MiB and 120-character profile describes rehearsal limits.

| Destination | Beyond the rehearsal | Remaining acceptance |
|---|---|---|
| X | `factory/x_pilot_cli.py`, `factory/x_operator.py` and `docs/S3_X_FIRST_PUBLICATION.md` describe and implement a separate operator pilot with exact reservation, typed confirmation, cost checks and OAuth. | Confirm delivery through an authorized account and native post ID. Opening the window proves no delivery. |
| YouTube | Separate channel verification, private package and resumable transfer code. `factory/backend/services/youtube_private_session.py:59` requires `resumable.chunk` and `resumable.status`, both absent in shipped `configs/youtube.toml`. | Verify applicable quota rules and consent, then test one private transfer, channel ownership, visibility and interrupted-session recovery. |
| Instagram, TikTok, Threads, Bluesky | The mock adapters exercise platform-shaped requests and responses. | No connected production dispatch or real destination receipt established. |

The generic Connections list returns static `NOT_CONNECTED` for YouTube, TikTok and Instagram. It cannot certify account grants. The Postiz trial in `docs/oss/CONNECTED_SOURCE_TRIALS.md` reached anonymous HTTP 401. Testing one connected destination and reconciling an uncertain submission without duplicate delivery remain open.

#### H. Discovery and acquisition

- `factory/backend/discovery/{profiles,service,maintenance,youtube}.py` support YouTube `CLIP_SOURCE` profiles, account defaults, queries, language, region, freshness, exclusions, bounded pagination, quotas and manual or daily runs. Scheduling requires the maintenance process and workers. A configured always-on runner was outside this inspection.
- `ranking.py` compares views with channel medians and velocity with similar-age uploads. Optional niche relevance and short potential use metadata only. Insufficient data or blocked AI remains explicit. `frontend/src/pages/discovery/Results.tsx` shows rights and provenance. The Instagram SDK trial in `docs/oss/CONNECTED_SOURCE_TRIALS.md` constructed requests with synthetic IDs and obtained no live candidates.
- **Missing handoff.** `factory/backend/discovery/provider.py` excludes downloads. No integrated Discovery-to-acquisition-to-clip path was found. The acceptance target in `docs/REUSE_FIRST_MVP.md` still needs an authorized source, durable acquisition identity, repeat scans, restart without duplicate outputs, isolation of failures and delivery into Review. A metadata result supplies no permission to reuse or publish the media.

#### I. Studio, design coverage and language

- `docs/STUDIO_DESIGN.md` links [landing](https://www.figma.com/design/BmITX97whNMzBxzHFSEkER?node-id=8-2), [product](https://www.figma.com/design/BmITX97whNMzBxzHFSEkER?node-id=7-2) and [components](https://www.figma.com/design/BmITX97whNMzBxzHFSEkER?node-id=6-2). `frontend/src/styles/tokens.css` matches the documented canvas, text and accent values `#11131B`, `#E8EAED`, `#FF5800`. `main.tsx` isolates the bilingual landing from Studio. `App.tsx` routes Overview, Accounts, Queue, Providers, Connections and account-scoped Discovery, Daily, Review, Social, Avatar and Creative Library.
- `frontend/src/i18n/index.tsx` defaults to Russian and synchronizes the RU/EN preference across browser cache and backend independently of media language. The newer `frontend/src/review/messages.ts` includes both languages for zero-duration first/last words. `frontend/e2e/{landing,beta-studio}.spec.ts` cover 320, 390, 768 and 1440 px in each locale, overflow and keyboard interaction, with fixtures for selected states. The saved 390 px Russian Mira screenshot shows the two separate consents and Review action. This comparison used design documentation, source and saved evidence. See section 5 for the live component token match. Full visual parity and translation coverage remain unverified.
- **Visible gaps.** `frontend/src/layout/nav.ts:48–57` and `App.tsx` route Planner, Autopilot, Generators, Templates, Analytics, Experiments, Learning and Community to upcoming pages. `pages/Branding.tsx` shows a schematic and defers upload, while Daily supports its own partner PNG. Account onboarding still points to configuration files and seeding. An end-to-end onboarding test from a clean installation would expose these boundaries early.
