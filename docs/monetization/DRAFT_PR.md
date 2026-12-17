# Proposed draft pull request

**Title**  Daily · schedule two local VK × Ozon rehearsals per account and stop at exact Review

**Branch**  `codex/monetization-two-slots-proposal`, based on [7a528c17](https://github.com/nugamak/AIContentFactory/commit/7a528c17e6ea55224fd6a3cc5ce79e75ed43c6e3). This document is a proposal. No remote PR number has been assigned.

## User result

In the existing account's Daily profile, opt in to a local rehearsal, enter two topics, choose two distinct times in the account's zone, set editing rights, and optionally configure an owned timed PNG. The two jobs reuse the local episode coordinator. Each should produce its own immutable cut and exact Review link. A user can pause the schedule and later clear the opt-in. The default profile and existing day-one assignments remain valid.

## Review focus

- Migration 0026 retains original account data and slot-one identities. Test single-slot rollback. Refuse lossy rollback if a second schedule or its history exists.
- Two successor ticks, independent fences and one queue. Check crash replay, day boundary, topic normalization and duplicate dialogue rejection. The dashboard resolves the earliest next occurrence.
- Retain the banner recipe, rights and geometry. A two-second video is explicitly rejected as a banner. Changes to a saved profile cannot mutate an already pinned master.
- Restrict the exercise to local production through Review. No app-provided advertiser key, product, rate, direct publishing adapter, revenue accounting change, auto-approval or marketing assertion.
- Remaining work requires real offer evidence, deterministic claims and statutory disclosure review, a commercial master and explicit owner acceptance. See [the design](MVP.md) and [program register](PROGRAMS.md).

## Evidence required before integration

See [test scope](ACCEPTANCE.md). Re-read the current base and overlapping PRs. Reserve the next free Alembic revision, verify that the branch has a single migration head and that a populated 0025 database survives upgrade. Check the actual merge candidate on hosted Windows, Ubuntu and Web, review all unresolved threads and retain the current product branch owners. Local tests do not satisfy hosted CI. This track has no merge authorization in the current request.

## Operational fallback

Use a distinct rehearsal data folder. Disable preparation, cancel outstanding jobs through Queue or use the global stop. Keep the prior app and its pre-upgrade data intact. Restore a verified backup into a separate directory for an older binary. Never delete or rewrite the paired history to make downgrade succeed.
