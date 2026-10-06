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
