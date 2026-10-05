# Decisions

Answers to the questions in `docs/PHASE1_REPORT.md` section AN. Newest first within each date.

## 2026-09-29

| # | Question | Decision |
|---|---|---|
| AN-1 | Project path on the laptop | `C:\Users\agai2\AIContentFactory` (no admin rights needed) |
| AN-2 | Python version | 3.11, managed by `uv` (`.python-version`) |
| AN-3 | FFmpeg location | Copy the 9.0.2 essentials build into `tools\ffmpeg\` (git-ignored). Config points there; the Desktop copy is only a fallback |
| AN-4 | First publishing platform | YouTube |
| AN-5 | Rights status UNKNOWN | Download for analysis and editing is **allowed**. **Auto-publishing is blocked** (spec §32): an UNKNOWN clip is published only after the user approves it manually in REVIEW. The user asked for automatic publishing of UNKNOWN content; that was declined, because unattended mass re-uploads of third-party media infringe copyright and put the channels at risk of strikes and termination |
| AN-6 | Account time zone | `Asia/Tashkent` for Gaming and Food (changeable per account) |
| AN-7 | AI providers | Google Gemini and OpenAI keys. Everything must also run on `MockAIProvider` without keys. Default budget limits: not decided yet; they stay at 0 (paid AI calls disabled) until the user sets them |
| AN-8 | Phase 2 installs | Approved: report section E, step 1 (core only, no CUDA or media libraries). Added `tzdata`, which Windows needs for IANA time zones |
| AN-9 | Where development happens | Hybrid: code is written in the cloud and pushed to `nugamak/AIContentFactory` as pull requests; the user pulls and runs checks on the laptop. Switch to local Claude Code when GPU work starts (Phase 7) |

## 2026-09-30

| # | Question | Decision |
|---|---|---|
| P2-OK | Phase 2 verification on the laptop | Passed (`factory init`, `factory doctor`, `factory test`). Phase 2 approved |
| P3-GO | Start Phase 3 | Approved: queue, leases, Job Objects, GPU mutex, crash recovery, fault tests. No new packages: `psutil` and `pywin32` are already approved (section E, step 1) |
| P3-OK | Phase 3 verification on the laptop | Passed. PR #2 merged on the user's instruction |
| P4-GO | Start Phase 4 (Web Control Center) | Approved. Spec reference given as `MASTER_SPEC_v4.4.md`, which is not in the repository; Phase 4 follows `docs/MASTER_PROMPT.md` plus the user's Phase 4 brief (reported to the user) |
| P4-PKG | Frontend packages | Approved: Vite, React, TypeScript, TanStack Query, React Router (section E) plus `lucide-react` (icons), `@fontsource-variable/inter` and `@fontsource-variable/jetbrains-mono` (fonts served locally, no CDN) and `@playwright/test` (dev only). No UI kit, no Tailwind: own design tokens in CSS |
| P4-DATA | Demo data in the UI | Allowed only when labelled DEMO, kept in `frontend/src/demo/`, off by default and never mixed with live state. Telemetry is never invented: unavailable values show as unavailable |
| P41-GO | Phase 4.1 (final polish of the Control Center before merge) | Approved scope: RU/EN localization, AnyModel gateway foundation, AI role routing, consensus / output schema / safety / costs foundations, UI fixes. No Phase 5 work |
| P41-SPEC | `MASTER_SPEC_v4.4.md` | Still not in the repository. Not recreated or guessed; Phase 4.1 follows the user's brief. The user adds the file before Phase 5 |
| P41-LANG | Interface language | Russian by default, English optional (Settings → Interface). Stored per installation in `system_state` (`ui.preferences`), cached in the browser. It never changes an account's content / source language. Canonical backend values (enums, stage IDs, config keys) are never translated, only mapped for display. Logs stay raw |
| P41-GW | AI gateway | AnyModel (`https://anymodel.org/v1`, OpenAI-compatible) is the first production cloud gateway, behind the generic `AIProvider` interface. Base URL: `ANYMODEL_BASE_URL` (https only). Key: Windows Credential Manager via `factory ai set-key` (hidden prompt), or `ANYMODEL_API_KEY`. Never in the repository, the database, the UI, API responses or logs. Supersedes AN-7: direct Gemini / OpenAI / Anthropic / DeepSeek keys become future, optional providers |
| P41-ROLES | Model per pipeline role | Pipeline code asks for a role, never a model. Defaults in `configs/ai_routing.toml`: BULK_FILTER `ds/deepseek-v4-flash`, SECOND_FILTER `qwen/qwen3.8-max`, PRIMARY_ANALYSIS `ag/gemini-3.7-flash-high`, FINAL_REVIEW `cx/gpt-6-luna`, TIE_BREAKER `cc/claude-sonnet-5`, VISION_ANALYSIS `glm/glm-4.6v`, CONTENT_SAFETY `am/nemotron-3.5-content-safety`. Overrides from the UI are stored in `system_state` (`ai.role_routing`). No prices are hardcoded |
| P41-LOCAL | Local AI | Disabled and deferred. No Ollama, no local model download, no probing on page load. Routing mode default `CLOUD_ONLY`; local modes are shown but not selectable until a local runtime is configured |
| P41-PAID | Paid AI calls | Still disabled (AN-7 budgets stay 0). Phase 4.1 makes no AI call; "Test connection" is disabled until the provider client exists (Phase 5+). Costs show "—" with no calls, 0 only for a real zero, and "unknown" when a call's cost is unknown |
| P41-SAFETY | Content-safety model | SAFE / REVIEW / BLOCK is an auxiliary signal only. It never overrides rights: UNKNOWN rights still block auto-publishing (AN-5) |
