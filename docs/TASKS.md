# Phase 5 — Discovery Foundation (CLOSED)

Scope (DECISIONS FA-P5SCOPE, user brief of 2026-10-06): YouTube only, DiscoveryIntent CLIP_SOURCE only, search and
metadata only. Branch `claude/phase-5-discovery-foundation-s67ke8` from main `2770530`, merged into main with PR #7 on
2026-10-12 (merge commit `97734cc`). Phase 5 is closed (DECISIONS P5-CLOSE). Phase 6 is not started. Decisions: DECISIONS P5-*.

## 1. AI foundation (spec §45, §45B, §91A, §126, §140, §156)
- [x] `ChatModelProvider` contract, opaque `ModelRef(provider_id, model_id)`, `ProviderRegistry` from `configs/ai_routing.toml`
- [x] RoleRouter: role -> primary + ordered fallbacks; overrides `{provider, model}` through the audited P42-AUDIT command
- [x] AnyModel as one provider instance (httpx retries off); `MockAIProvider` for tests, CI and the e2e run
- [x] Versioned prompts (`configs/prompts/`), prompt id/version/sha256 and request/output hashes in `ai_calls`
- [x] Outcomes SUCCESS / DEFINITE_FAILURE / OUTCOME_UNKNOWN; fallback only after a definite failure
- [x] Paid AI off by default (caps 0); budget reservation before submission; beta caps only on an explicit, audited switch
- [x] Every `ai_calls` row owned by one DiscoveryRun or GLOBAL with a reason (check constraint)
- [x] A stopped worker's calls are settled (unsent -> released, out -> OUTCOME_UNKNOWN); a possibly billed batch is never resent
- [x] A run that is no longer RUNNING, or whose worker lost its job lease, reserves and sends no AI call, not even a
      fallback; a subject is claimed once per run (P5-FENCE, `jobs/fence.py`)
- [x] A credential belongs to its provider instance; `factory ai set-key | clear-key --provider <instance>` (P5-CRED-INSTANCE)

## 2. Discovery data (spec §18A, §14A, §122A)
- [x] Migration 0005: discovery_profiles, discovery_runs, discovery_events, sources (factory-wide), source_metric_snapshots,
      source_scores, quota_ledger; `version` on mutable rows; `ai_calls` run ownership
- [x] One score of a kind per source and run: `uq_source_scores_run_source_kind` (P5-SCORE-UNIQ)
- [x] Upgrade from 0004 keeps data (legacy `ai_calls` rows become GLOBAL); downgrade back to 0004

## 3. YouTube SourceProvider (spec §29A)
- [x] `search.list` + `videos.list` + `channels.list` / `playlistItems.list` (channel baseline) only; no download, no scraping
- [x] API key in Windows Credential Manager (`factory youtube set-key`) or `YOUTUBE_API_KEY`; never logged or returned
- [x] Provider errors mapped to Factory codes; provider text never shown; pagination and fan-out bounded by config
- [x] Fixture mode (`FACTORY_YOUTUBE_FIXTURE_FILE`) for tests, e2e and CI: no network, no quota

## 4. Quota ledger (spec §29A, §101)
- [x] Ledger row per call, reserved before the call; Google quota day (Pacific) vs the Factory allowance
- [x] Quota facts re-verified against Google's documentation on 2026-10-12 (P5-QUOTA-VERIFIED)
- [x] Daily search allowance 100, per-profile allocation (sum over active profiles <= allowance), hard stop
- [x] Provider quota exhaustion (quotaExceeded) stops the run and blocks that bucket until the quota day ends
- [x] Search checkpoint after every search call: a retry repeats at most the call that was out, and none once the results are written; no start when the metadata units are used up; a cancelled run books nothing

## 5. Retention (spec §29A Route A)
- [x] Snapshots at retain_until (observed_at + 30 days), scores at expires_at, Source metadata and licence evidence at
      refresh_due_at; runs, events, ledger and `ai_calls` kept; hourly purge job + `factory discovery retention`

## 6. Source-level dedup (spec §26)
- [x] Unique (provider, external_id), canonical URL; concurrent upsert race test

## 7. Rights metadata (spec §32)
- [x] Provider licence stored as evidence; rights status UNKNOWN on every Source; nothing sets OWN / LICENSED

## 8. Ranking (spec §14A)
- [x] CHANNEL_OUTLIER and VELOCITY (deterministic), NICHE_RELEVANCE and SHORT_POTENTIAL (AI, metadata only)
- [x] `ranking-v2`: VELOCITY compares only uploads of a similar age; AI scores stored per batch
- [x] Levels + reasons + provenance; insufficient evidence instead of a number; no virality probability
- [x] Levels with reasons fit Route A: your decision of 2026-10-11 (DECISIONS P5-LEVELS)

## 9. Discovery UI (spec §161, §7)
- [x] `/a/<slug>/discovery`: Results, Profiles, Account defaults tabs; no second account selector
- [x] Profiles: create, edit, pause/resume, delete (archive), Run now; run state while running; results with signals,
      why found / why ranked, rights UNKNOWN, provenance, freshness, quota impact
- [x] States: no API key, quota exhausted, API failure, no results, profile not configured, run in progress,
      source unavailable / deleted; no raw provider text or stack traces
- [x] Providers page: routing per provider instance, paid AI switch, YouTube key and quota
- [x] RU / EN; no overflow at 1280 / 820 / 390 / 360 px

## Verification
- [x] Python tests, migration: single head, fresh upgrade, upgrade from 0004 with data, downgrade
- [x] Frontend typecheck, build, Playwright e2e (discovery on the fixture + mock provider)
- [x] CI green (Windows, Ubuntu, web UI) on PR #7 at `15103fb`, after the 2026-10-12 pre-merge fixes
- [x] **Your review**: final review done (no merge blocker), PR #7 merged on 2026-10-12

## Next
There is no "Phase 6" (superseded by DECISIONS PD-SLICES, 2026-10-13). The next work is the first wedge, built as
slices S1 File → Suggestions, S2 Review, S3 YouTube, S4 Results (S5 Watch Folder optional, after S1–S4). S1 starts
only from verified main, on your go; its checklist goes here then.

S1 order constraints (not a task list):
- A dependency / environment spike comes first, before any S1 dependency is approved (PD-PKG).
- The deterministic S1 path works end to end first.
- Paid `CLIP_SELECTION` only after the `ai_calls` PIPELINE_RUN owner / fencing fix is tested and every paid-AI gate
  in PD-CLIPSELECTION holds.

Compatibility note (not a task list): the approved policy PD-RIGHTSREVIEW is stricter than parts of the current
runtime/UI wording. Before any wedge publication path becomes usable, reconcile the backend/UI wording and behaviour so
UNKNOWN rights can never be published merely through a manual approval. Known references today (not changed now):
`factory/backend/config/models.py` around lines 103–105 (validator comment and error text); the rights/review copy in
`frontend/src/i18n/en.ts` / `ru.ts` (`rightsText`, `rightsTip`, `unknownRights`, `rightsUnknown`, the Security
`rights` card). As of 2026-10-13 no code path publishes anything: no publish handler, no approval endpoint, and the
Content Inspector's approve button is a disabled DEMO placeholder.

## Not in Phase 5 (by design)
yt-dlp, media download, Whisper / ASR, clipping, rendering, publishing, Characters, Viral Remake, GenerationRecipe,
MediaGenerationProvider, ContentPattern, Copilot, MCP, monetization, analytics learning loop, any second Source provider.

# Phase 4.2 — Pre-Phase 5 closeout (CLOSED)

Scope (FA-P42, user brief of 2026-10-05): exactly four areas, no Phase 5 work. Branch `claude/phase-4-2-pre-phase5-closeout`,
merged into main with PR #5 on 2026-10-06. Phase 4.2 is closed (DECISIONS P42-CLOSE).

## A. AI routing audit (FA-MUTATION, P42-AUDIT)
- [x] Role model and routing mode changes go through audited service commands with a typed actor
- [x] Tests: update, audit row, actor, unchanged reads, failed update leaves no audit row or state

## B. Money (FA-MONEY, P42-MONEY)
- [x] `ai_calls` costs as int64 micros + ISO 4217 currency, existing USD values converted, NULL stays unknown (migration 0004)
- [x] Cost summary groups by currency; API returns integers
- [x] Migration and money tests (conversion, NULL vs 0, constraints, downgrade round trip)

## C. Navigation and account scope (FA-NAV, P42-NAV)
- [x] Account pages under `/a/<slug>/...`, slug immutable; whole-factory pages outside `/a/`; old links redirect
- [x] One account selector ("All accounts" on whole-factory pages); switching keeps the sub-page
- [x] SOON sections hidden by default, one "show upcoming" setting in Settings; routes kept
- [x] Sidebar: "This account" and "Whole factory"; neutral provider wording; Queue account filter and chip; Branding account-scoped
- [x] e2e updated; no overflow at 1280 / 820 / 390 / 360 px

## D. Intentional worker stop (P42-STOP)
- [x] `terminate_workers` trusts the observed process exit (PID + create time), `is_alive()` only as fallback
- [x] Regression test: a stopped worker that still looks alive keeps its attempt, no crash backoff
- [x] An intentional stop does not count toward the slot's crash/failure count and gets no restart backoff (final review fix)

## Verification
- [x] Python tests, migration upgrade + downgrade
- [x] Frontend typecheck, build, Playwright e2e
- [x] CI green (Windows, Ubuntu, web UI) on PR #5 and on main after the merge
- [x] **Your review**: final review done, PR #5 merged on 2026-10-06

## Next
Phase 5 (DECISIONS FA-P5SCOPE) is not started. It starts only from verified main after this closeout, on your go;
its checklist goes here then.

# Phase 4 — Web Control Center

Goal (report section AL + the user's Phase 4 brief): a polished local Control Center on 127.0.0.1 that shows what the
factory is doing, edits discovery, reflects the real queue and workers, and lays out every later section.

## Backend (no change to the Phase 1–3 architecture)
- [x] Seeding never overwrites edits made in the UI (seed compares with the last *seed* version)
- [x] Telemetry service: CPU, RAM, disk, GPU/VRAM via nvidia-smi (cached 2 s); unavailable is reported, never zero
- [x] API: system status + notices, telemetry, kill switch, doctor, settings, security, logs
- [x] API: accounts (views, discovery edit as a new config version, temporary topic, manual search, end override, pause/resume)
- [x] API: queue jobs / summary / errors / cancel / retry / self-test; workers + GPU lock
- [x] API: connections, AI providers (+ routing mode stored in `system_state`, Ollama probe), costs, content (honest empty)
- [x] CSRF guard on state-changing requests (`X-Factory-Request` + origin check), security headers, CSP
- [x] The built UI is served by `factory serve`; `factory ui build` builds it

## Frontend
- [x] Design tokens (color, space, radius, type, elevation, status, motion) and base styles
- [x] Components: Button, Badge/StatusBadge, Card, MetricCard, ResourceGauge, PageHeader, EmptyState, ErrorState,
      ComingSoon, Skeleton, Tooltip, Segmented, Field, ConfirmButton, Toast, Popover, JobStepper, WorkerCard,
      AccountCard, ConnectionCard, PlatformMark, DemoBadge
- [x] Shell: grouped sidebar (21 sections), top bar (account, status, jobs, CPU/RAM/GPU/VRAM/disk, notifications, STOP)
- [x] Dashboard, Accounts, Account detail (10 tabs), Discovery (4 modes, progressive disclosure), Queue, Workers
- [x] Content Library (grid + table, DEMO data), Content Inspector (9:16 player, safe zones, 9 panels)
- [x] Branding, Connections, AI Providers (cloud + local, routing), Costs, Logs, Security, Settings (+ doctor)
- [x] Coming-soon pages: Planner, Autopilot, Generators, Analytics, Experiments, Learning, Templates, Community
- [x] Empty / loading / offline / error / not connected / coming soon states
- [x] Responsive: desktop, laptop, tablet, mobile (drawer navigation, compact telemetry)

## Verification
- [x] Python tests (Phase 2–3 unchanged + 28 API tests)
- [x] Frontend typecheck + production build
- [x] Playwright e2e: 10 flows (dashboard, account switch, discovery modes, save, manual search, queue, STOP, library, all sections, mobile nav)
- [x] Visual review of rendered pages at 1440 / 1280 / 820 / 390 px, defects fixed
- [x] CI green (Windows + Linux tests, web UI build + e2e)
- [ ] **Your review in the browser on the laptop**

## Not in Phase 4 (by design)
Discovery runs (Search now, Dry run, Start autopilot) are Phase 5; the buttons exist and say so. Content, analytics and
costs have no data until their phases; nothing is invented to fill them.

# Phase 4.1 — Final polish before merge

## Localization
- [x] Lightweight typed i18n (`frontend/src/i18n`): `en.ts` defines the shape, `ru.ts` must match it at compile time
- [x] Russian default, English optional; Settings → Interface → Language, persisted by the backend (`/api/ui/preferences`)
- [x] All user-facing text translated; technical names (CPU, VRAM, FFmpeg, API, model IDs, …) and logs stay as is
- [x] Canonical values (modes, job states, stage IDs) mapped for display only; API and database unchanged
- [x] Discovery: "Язык источников" is the content language, independent of the UI language
- [x] Backend notices carry a `code` + `params`, translated in the UI

## AI foundation (no AI calls)
- [x] Generic `AIProvider` + `AnyModelProvider` (base URL from config, key from Credential Manager or env, never exposed)
- [x] `factory ai set-key | clear-key | status`
- [x] Role routing from `configs/ai_routing.toml` + UI overrides with capability checks
- [x] Validated model output schema (`CandidateScore`, `SafetyResult`), consensus funnel plan + tie-breaker rule
- [x] `ai_calls` table (migration 0003) and cost summary: none / zero / unknown kept apart
- [x] AI Providers page: AnyModel, routing mode (CLOUD_ONLY), role routing, consensus, direct (future), local AI (later)
- [x] Connections page: platforms only

## UI fixes
- [x] Worker role text no longer truncated; Branding preview labelled DEMO; Queue stage labels translated
- [x] Russian visual QA at 1440 / 1280 / 820 / 390 px plus English toggle, defects fixed

## Verification
- [x] Python tests (126, Phase 2–3 unchanged)
- [x] Frontend typecheck + build
- [x] Playwright e2e: 17 (11 English flows + 6 localization checks)
- [ ] CI green
- [ ] **Your review in the browser on the laptop**
