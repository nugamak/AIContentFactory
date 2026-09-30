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
