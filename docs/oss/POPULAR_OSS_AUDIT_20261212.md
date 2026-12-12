# Source audit by GitHub popularity

The [ranked queue](OSS_POPULARITY_QUEUE_20261212.csv) is a snapshot of the 221 GitHub repository records classed as `DOCS_ONLY` in Factory at `647d69d195f328bcd0cc07594752e0cdf53269e5`. GitHub public repository search and repository lookups returned star counts for 220 records on 2026-12-12 at 14:50 UTC. Repository IDs tie the counts to inventory identities. The remaining lookup for `genmoai/mochi` returned no public record by exact canonical path or numeric ID `855533850`. Keep that entry unranked until its identity or visibility can be resolved.

The five highest ranked repositories advanced to source review. The only fresh runtime result in this batch is the yt-dlp replay parser on Windows. The batch advances the audit registry and adds no application component. Each source review is limited to the specified files; Windows service startup and resource use were left unmeasured for the four source-only entries.

| Rank | Repository and revision | Stars | Evidence in this batch | Decision |
|---:|---|---:|---|---|
| 1 | [obra/superpowers](https://github.com/obra/superpowers/tree/522986dabe61efd8bee711a6ffe30df679cf6195) | 336,719 | Source reviewed | DEFER installation |
| 2 | [yt-dlp/yt-dlp](https://github.com/yt-dlp/yt-dlp/tree/c404ebb1d95c121005dccef65b551abe3b785cca) | 214,889 | Source reviewed; Windows component run | DEFER Discovery attachment |
| 3 | [n8n-io/n8n](https://github.com/n8n-io/n8n/tree/306b2f2e34db7363bac9cd46dbd5599dddd9a949) | 213,926 | Source reviewed | DEFER runtime dependency |
| 4 | [langgenius/dify](https://github.com/langgenius/dify/tree/bd8cf4f46ac01e5c6fa6747c79c3e242daaa5240) | 162,894 | Source reviewed | DEFER orchestration service |
| 5 | [langflow-ai/langflow](https://github.com/langflow-ai/langflow/tree/cd11f71272941a78ba40f7139026988d90a47eaf) | 157,239 | Source reviewed | TEST_FIRST with an operator-authored flow |

## Superpowers

`hooks/hooks.json` registers `SessionStart`. `hooks/run-hook.cmd` is the Windows wrapper and looks for a shell including Git for Windows Bash. `hooks/session-start` injects the introductory skill text into agent context. `skills/verification-before-completion/SKILL.md` calls for fresh command output before a verification claim. `skills/finishing-a-development-branch/SKILL.md` covers testing the merged result and distinguishes externally managed worktrees.

Factory already requires current commit or merge-tree evidence and delegates `main` integration to one chat. Fresh verification is the useful practice here. Installing a general session hook adds agent-wide instructions and a shell dependency without closing a workflow gap in Daily, ShotPlan or Review. No GPU or model is involved in the examined hook. The root MIT license allows commercial reuse with the required notices. No skill or hook was installed, copied, or run. [Source and license](https://github.com/obra/superpowers/tree/522986dabe61efd8bee711a6ffe30df679cf6195/hooks), [MIT license](https://github.com/obra/superpowers/blob/522986dabe61efd8bee711a6ffe30df679cf6195/LICENSE).

## yt-dlp

`YoutubeIE._extract_heatmap` in `yt_dlp/extractor/youtube/_video.py` reads marker mutations and preserves their explicit start and duration. It returns partial or out-of-range values for some invalid input. The existing Factory [YouTube metadata adapter](../../factory/backend/discovery/youtube.py) reads provider metadata and rights fields without scoring clips using a replay heatmap. PR [#158](https://github.com/nugamak/AIContentFactory/pull/158) already evaluated the public-response boundary and compared TubeHaus with the released yt-dlp wheel. This check compares only current-source parser behavior with that wheel.

Native Windows AMD64, Python 3.14.7. Imported the pinned upstream module and the 2026.12.6 wheel in separate processes with socket connections blocked. The five synthetic marker fixtures from PR #158 returned identical rows in both processes. Counts below are returned rows and rows with finite scores within 0–1 and valid nonnegative, increasing time bounds. The invalid cases included a negative start, reversed interval, score above one and invalid duration. [Measured output and file digests](POPULAR_OSS_YTDLP_RUNTIME_20261212.json).

| Fixture | Returned | Valid |
|---|---:|---:|
| Equal intervals | 10 | 10 |
| Gaps and uneven intervals | 11 | 11 |
| Three markers | 3 | 3 |
| Malformed intervals | 14 | 10 |
| Missing markers | 0 | 0 |

This parser needs only Python for the measured path; `pyproject.toml` declares Python 3.11+ and no mandatory package dependency. No media or FFmpeg was required for this probe. The selected source is available under the root Unlicense. Service data and media rights are separate. A confirmed, authorized provider of replay timestamps and an explicit invalid-row filter are the remaining prerequisites for testing this signal inside Discovery. [Pinned parser](https://github.com/yt-dlp/yt-dlp/blob/c404ebb1d95c121005dccef65b551abe3b785cca/yt_dlp/extractor/youtube/_video.py#L2411), [license](https://github.com/yt-dlp/yt-dlp/blob/c404ebb1d95c121005dccef65b551abe3b785cca/LICENSE).

## n8n

`JobProcessor.processJob/runJob` in `packages/cli/src/scaling/job-processor.ts` loads persisted executions, declines crashed or cancelled ones, and tracks worker ownership while running. `isJobSuspendable/suspendRunningJobs` request suspension at a node boundary for suitable executions. `packages/core/src/execution-engine/workflow-execute.ts` records suspension state and resumes the execution stack. Streaming and session-bound jobs do not qualify for that suspension path.

The Factory [job queue](../../factory/backend/jobs/queue.py) already fences leases, reclaims expired work and addresses jobs by account and stage. The reusable idea is pausing long CPU transforms at an explicitly durable step. A separate workflow engine would still need to coordinate Factory leases, per-stage artifacts, GPU ownership, and exact Review versions. This queue path adds Node and the Redis/Bull worker stack. The pinned source build specifies Node 26+ and pnpm 12.4.2+. Windows startup was not tested. No model or media assets are required by the inspected paths.

The root Sustainable Use License permits internal business use and limits distribution and provision to others. Enterprise paths require the separate enterprise license. A commercially distributed or hosted Factory dependency needs a separate rights decision. [Worker source](https://github.com/n8n-io/n8n/blob/306b2f2e34db7363bac9cd46dbd5599dddd9a949/packages/cli/src/scaling/job-processor.ts), [build manifest](https://github.com/n8n-io/n8n/blob/306b2f2e34db7363bac9cd46dbd5599dddd9a949/package.json), [license](https://github.com/n8n-io/n8n/blob/306b2f2e34db7363bac9cd46dbd5599dddd9a949/LICENSE.md).

## Dify

`WorkflowRunByIdApi.post` in `api/controllers/service_api/app/workflow.py` authorizes an app token, accepts a workflow version ID and dispatches through the generation service. `api/services/workflow_service.py` implements published-workflow lookup and publication. `WorkflowEntry.run` in `api/core/workflow/workflow_entry.py` yields graph engine events. This is relevant when separately authored prompt graphs need published revisions and execution IDs.

Factory already validates [local script and shot proposals](../../factory/backend/creative/local_script.py) and binds the accepted version and exact output artifact through the [Daily runner](../../factory/backend/services/daily_episode.py). No operator-authored multi-provider graph requirement was confirmed. The inspected self-hosted Compose path includes API and worker containers, Postgres and Redis. Container execution on Windows was untested. Model access, weight licenses and inference cost depend on the selected nodes and were outside this workflow source pass.

The root modified Apache 2.0 terms require written authorization for multi-tenant operation and apply branding conditions to use of the frontend. Reopen for a concrete separate deployment and review the intended workspace model first. [Versioned run API](https://github.com/langgenius/dify/blob/bd8cf4f46ac01e5c6fa6747c79c3e242daaa5240/api/controllers/service_api/app/workflow.py#L488), [Compose stack](https://github.com/langgenius/dify/blob/bd8cf4f46ac01e5c6fa6747c79c3e242daaa5240/docker/docker-compose.yaml), [license](https://github.com/langgenius/dify/blob/bd8cf4f46ac01e5c6fa6747c79c3e242daaa5240/LICENSE).

## Langflow

`simplified_run_flow` in `src/backend/base/langflow/api/v1/endpoints.py` resolves a saved flow and checks execute permission before handing off to the runner. `src/backend/base/langflow/processing/process.py` delegates override handling to `src/lfx/src/lfx/processing/process.py`. The latter's `process_tweaks` copies caller overrides, checks all requested changes before applying any, then mutates the working graph. This is a useful candidate for a controlled raw-text provider with a saved operator-authored graph.

Factory's [local proposal validation](../../factory/backend/creative/local_script.py) and [Director Rules](../../factory/backend/creative/director.py) already define the typed ShotPlan path. If an operator needs to author a graph, qualify the run API as a single optional provider. Verify strict bilingual results, rejection of out-of-contract fields, repeat execution with the same overrides, and exact identity of the selected Factory plan. The root MIT license requires notice retention. Model/gateway terms and weight rights depend on the chosen flow. The pinned root package declares Python 3.11–3.14 and `langflow-base`; Windows service launch and memory use were not measured. [Run API](https://github.com/langflow-ai/langflow/blob/cd11f71272941a78ba40f7139026988d90a47eaf/src/backend/base/langflow/api/v1/endpoints.py#L1296), [override implementation](https://github.com/langflow-ai/langflow/blob/cd11f71272941a78ba40f7139026988d90a47eaf/src/lfx/src/lfx/processing/process.py#L565), [license](https://github.com/langflow-ai/langflow/blob/cd11f71272941a78ba40f7139026988d90a47eaf/LICENSE).

## Continuation

The next ranked entries are taste-skill, impeccable, Whisper, Open Design and Playwright. Keep the two skill and design reviews scoped to reusable pieces for the designated design workstream. Compare Whisper against the existing Faster Whisper decoder before repeating any timing trial. Preserve the observed star ranking as intake order. Use the actual workflow gap and test result to make an adoption decision.
