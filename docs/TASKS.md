# Current release — reuse-first connected MVP (2026-12-04)

- [x] [Read back the exact Review subject](DECISIONS.md#2027-01-02--read-back-the-exact-review-subject) and require a new explicit approval after master replacement, including byte-identical replacements.

- [x] [Topic-driven linked Daily shots](DAILY_EPISODE.md#connected-shots-from-a-topic) via the existing scheduler, local writer, managed Wan and Review. Source permission and restart regressions are covered. Review still requires the owner’s decision.

- [x] [Desktop session controls and account overview](BETA14_AUTOPILOT.md) for scheduled original retrieval, local Daily and mock dispatch. Keep live publication and paid generation separately gated.

- [x] [Retrieve a completed Replicate video](oss/CONNECTED_SOURCE_TRIALS.md#completed-video-handoff) for manual Daily import. Offline transport tested through an unapproved Review master. Live account acceptance remains open.

- [x] [Windows Daily OTIOZ transfer](oss/DAILY_OTIO_SOURCE_EXPORT.md#desktop-transfer) with native file selection, verified copies, repair after a move and editor profile comparison.

The [Factory Studio design handoff](STUDIO_DESIGN.md) records the product page, shared design system, dedicated Daily entry point and screen audit for integration.

See [the owner decision](DECISIONS.md#2026-12-04--reuse-first-connected-mvp) and [execution handoff](REUSE_FIRST_MVP.md). The OSS audit continues to supply ready solutions for these workflows. Existing historical checklists below do not set the new release order.

- [ ] Qualify a ready publishing backend (Postiz versus the existing native paths) and connect a real target account when the required access is available.
- [ ] Complete the normal long-recording -> clip selection -> vertical framing -> captions/partner graphic -> exact reviewed master workflow; compare useful OpenShorts components with existing S1.
- [ ] Add actual local/external AI connection checks and result import, beginning with a bounded ready executor rather than a new generation engine.
- [ ] Complete daily topic -> script -> saved voice/avatar -> video -> Review -> configured publication, using existing queue/artifact contracts.
- [ ] Qualify Instagram discovery for actual supported accounts/hashtags or an explicitly identified data source; retain the distinction between reference links and authorized source files.
- [ ] Prove publication identity/status, scheduled behavior and interruption recovery with real receipts; keep mocks, drafts/private uploads and public posts distinct.
- [ ] Reconcile the remaining owner-access steps and expand the verified path to the intended accounts and YouTube/Instagram scenarios.

All items are implementation/acceptance work, not claims that this documentation change completes them. The primary application chat owns main integration; the OSS chat implements isolated, evidence-backed adoption PRs.

## Earlier implementation checklists

# S3 — YouTube

## S3-A — Local publication readiness (accepted)

- [x] Check the current human approval, exact edit and master, fresh master bytes and current source attestation.
- [x] Clarify the difference between source rights and creative approval in the English and Russian UI.
- [x] Owner accepted the local checks on main `def6856` ([PR #41](https://github.com/nugamak/AIContentFactory/pull/41), CI_NOT_VERIFIED).

Call `POST /api/accounts/{slug}/content-items/{item_id}/publication-readiness` explicitly with the UI request header,
`edit_version_id` and `artifact_id`. A successful response identifies the decision, master SHA-256 and source rights
version checked. A blocked check returns a reason in `detail.code`. This local check has no side effects or reusable
grant. A future upload must recheck readiness before using the master (PD-RIGHTSREVIEW, S2.2-ARTIFACT-STATE).

## S3 — Channel selection, verification and publishing

- [x] Account-scoped local channel selection (S3-B). Owner accepted main `75f8ff4` with CI_NOT_VERIFIED ([PR #42](https://github.com/nugamak/AIContentFactory/pull/42)).
- [ ] Read-only verification of the selected channel (S3-C, [PR #43](https://github.com/nugamak/AIContentFactory/pull/43)). Local tests use a simulated Google service. Live desktop consent and credential storage still require acceptance.
- [ ] Review action for checking the selected approved master and current rights ([PR #44](https://github.com/nugamak/AIContentFactory/pull/44)).
- [ ] Independent Video Uploads quota in the local ledger ([PR #45](https://github.com/nugamak/AIContentFactory/pull/45)).
- [ ] Private upload and reconciliation of an uncertain outcome (PD-YOUTUBE). The future uploader must explicitly send `status.privacyStatus = "private"`. Since 2 November 2026, even unverified API projects may default to public when the field is omitted. [Google revision history](https://developers.google.com/youtube/data/revision_history#november-2-2026) · [videos.insert](https://developers.google.com/youtube/data/reference/rest/v3/videos/insert).

# S2 — Review (S2.0 ADR accepted, S2.1–S2.3 complete)

The S2.0 EditDocument v1 ADR is recorded in `docs/DECISIONS.md` (S2-EDITDOC-01 .. 24), the S2.2A design in S2.2-*.
S2 works over COMPLETED S1 runs and never reopens them.

## S2.2A — Approval master backend (DONE)
Scope (DECISIONS S2.2-*): backend only. No Review UI (S2.2B), no captions (S2.3), no publication, no S1 run mutation,
no new dependency.

**Closed 2026-11-11.** [PR #26](https://github.com/nugamak/AIContentFactory/pull/26) merged into `main` as [9bd6d8a](https://github.com/nugamak/AIContentFactory/commit/9bd6d8aecc042c1ac756ae5f621de56272e48ea9). [CI #84](https://github.com/nugamak/AIContentFactory/actions/runs/43001855487) passed on that checkout
in all three jobs. See the [final acceptance](DECISIONS.md#2026-11-11--s22a-final-acceptance).

- [x] A: decisions recorded first (S2.2-ARCH .. S2.2-REVIEW, then S2.2-PROFILE-BENCH and S2.2-TESTS)
- [x] A: migration 0008 (APPROVAL_RENDER in the class CHECK) and the model; orphan-sweep fix (a held job protects a
      terminal run's files) and `s2.*` attempt directories; `requeue_in` / `cancel_in`; the job family
      (`review/family.py`); tests `test_migration_0008.py`, `test_s2_render_family.py`, `test_s2_sweep.py`
- [x] B: shared framing (`pipeline/framing.py`) / QA (`quality.media_checks`) primitives with the S1.4 / S1.5 suites
      green; profile benchmark and visual check (one tagging defect found and fixed), then `/1` frozen; runtime
      fingerprint guard; the `s2.approval_render` worker (`review/master.py`, `review/render.py`: HDR refusal, BT.709 SDR
      path, reuse / demotion, fenced commit); `s2.approval.qa/1`; tests `test_s2_approval_render.py`
- [x] C: render POST / GET status, master stream; review DTO (`approval_render` on every card); APPROVED (G2, demotion
      contract, replay); rights; account isolation; tests `test_s2_approval.py`
- [x] D: migration 0008 tests; S2.1 regression; sweep race (slice A rows and the real worker); queue concurrency; full
      backend suite 2109 passed / 2 skipped (the two symlink skips of this machine); `git diff --check` clean; the
      frontend does not call the review API (no build change)
### S2.2A safety completion (2026-10-30, local Codex writer gpt-6.1-sol)

- [x] Verified recovery checkpoint of all 29 original dirty entries, tracked/untracked source and Git index;
      no stash/reset/clean/commit. UI worktree preserved.
- [x] R1: uncached runtime identity and pinned ffmpeg/ffprobe invocation targets; fresh checks before media calls.
- [x] T1/T2/T3: regressions added for warmed stream cache, stat-key-preserving executable edits, and real G2 races.
- [x] A1: full bound-transcript SHA for NEW and all REUSE paths; approval remains exact-master G2 without an
      extra transcript rehash when captions are disabled; render profile /1 retained.
- [x] Late winner: verify real master/transcript bytes outside the transaction, preserving fence/account scope.
- [x] Safety targeted suite: 106 passed; real executable-copy integration: 2 passed. Full local Windows backend:
      2129 passed / 2 symlink skips (2026-10-31); external HTTP/socket guard, 0 external requests. Initial invalid
      spawn launcher corrected outside the repository; original queue race and clean full repeat passed.
- [x] Focused sanitized OPUS/ARGON/KIMI requests/manifests prepared outside the repository; exact source/evidence
      identities and offline results recorded in the verification report. ARGON/KIMI native JSON_SCHEMA routes remain
      STRUCTURED_OUTPUT_ROUTE_UNVERIFIED in the accepted Council; no fallback or Council change.
- [x] G10. The separate live OPUS `COMPACT_V1.1 / JSON_SCHEMA` contract acceptance passed.
- [x] G11. `SATISFIED_WITH_OWNER_ACCEPTED_LIMITATION`. OPUS and ARGON reviews and adjudication apply to their
      reviewed scope. The owner accepted skipping KIMI after the A/A1 timeouts. KIMI supplied no independent
      adversarial review. Owner approval and regression tests cover the CI82 follow-up delta.
- [x] G12. On `main`, Windows passed 2184 tests with 7 skips, Ubuntu passed 2183 with 8 skips, and web E2E
      passed 31. All jobs had zero failures. FFmpeg/ffprobe discovery and migration → seed → config passed on both Backend platforms.
- [x] G13. The owner accepted the original Backend snapshot and the CI82 delta before their respective publications.

## S2.1 вЂ” Edit / Review foundation (DONE, PR #25, merged as `9e69a40`)
- [x] Migration 0007 (S2-EDITDOC-22): `content_items` rebuild (pointers, composite FKs, `review_state` CHECK,
      `(id, account_id)` index), `edit_document_versions`, `review_decisions`, `artifacts(id, content_item_id)` index;
      G6 tests, `foreign_key_check`, composite FKs refuse another item / account
- [x] Immutable versions, lazy seed (`s1.seed/1`, exact S1 range + candidate word indexes, captions disabled),
      version creation (`s2.editdoc/1`), optimistic concurrency, `Idempotency-Key` replay (S2-EDITDOC-02 .. 08, 16)
- [x] Review decisions for REJECTED / CLEARED, the projection, exact replay; no APPROVE transition (S2-EDITDOC-06, 07,
      19)
- [x] Inbox / review read API, S1 preview stream, edit / version read APIs; no side effect on GET; `order_value` never
      in a DTO (S2-EDITDOC-20)
- [x] Tests (S2-EDITDOC-04 .. 08, 17, 19, 20; S1 run untouched; cross-account 404): `tests/test_review_s21.py` (46),
      `tests/test_migration_0007.py` (11, real DML on the composite keys); the four 0006 tests that pinned head
      `0006` now assert the head (still every 0006 property)
- [x] External review: Astra, APPROVE with one REAL_WARNING (a retried first reject of the virtual seed returned
      STALE_VERSION instead of a replay) fixed with a regression test, then APPROVE
- [x] Pre-commit assertions: `review_decisions.decision` already allows APPROVED / REJECTED / CLEARED (S2.2 needs no
      rebuild; S2.1 still refuses APPROVED); `s2.editdoc/1` pins the boundary rule, 350 / 450 ms caps and band (a change
      is `s2.editdoc/2`); both pinned by tests
- [x] **Your review**: final review passed; approved to commit locally
- [x] Push / PR: PR #25 merged

## S2.2B — Review UI (DONE)

- [x] Inbox, grid and focus, player, transcript boundary editing, render / approve / reject / undo, keyboard; designed
      through the visual-reference process

The owner accepted S2.2B on 2026-11-19 at `main` commit `c152f12`.
[PR #34](https://github.com/nugamak/AIContentFactory/pull/34) fixed keyboard focus after closing Reject.
[Post-merge CI #106](https://github.com/nugamak/AIContentFactory/actions/runs/44570948425) passed.
See the [final acceptance and Narrator coverage](DECISIONS.md#2026-11-19--s22b-final-acceptance).

## S2.3 — Captions (DONE)

- [x] [S2.3-A, PR #38](https://github.com/nugamak/AIContentFactory/pull/38). Enabling captions creates a new version
      with the style frozen by value and Inter v4.1 pinned by SHA-256. The libass-rendered master requires fresh approval.
- [x] [S2.3-B, PR #39](https://github.com/nugamak/AIContentFactory/pull/39). A selected-word correction is saved in a
      new version and preserves the source transcript and timestamps. A version conflict preserves the draft.

The owner accepted S2.3 on 2026-11-22 at `main` commit `3537271` after [post-merge CI #114](https://github.com/nugamak/AIContentFactory/actions/runs/45025129336) passed.
See the [S2.3 acceptance decision](DECISIONS.md#2026-11-22--s23-captions-final-acceptance).

# S1.5 вЂ” QUALITY_CHECKS, the technical QA gate (DONE, PR #24, merged as `5efbbc4`)

Scope (DECISIONS S1.5-*): branch `feat/s1-5-quality-checks` from main `3a1c112`. One run-level `s1.quality` stage on the
existing serial fence, its hand-over from the preview fan-in, per-item results in the existing QA columns and the run's
terminal outcome. No migration, no new dependency, no ML / LLM / VLM, no render, no publishing, no activation.

- [x] Audit and decisions first (S1.5-SCOPE, -STAGE, -START, -INPUT, -CHECKS, -IDENTITY, -RESULT, -COMMIT, -RETRY, -REUSE,
      -CANCEL, -SUCCESSOR, -LAYERS, -REVIEW, -TESTS)
- [x] `pipeline/stages.py`: `QUALITY`; `PREVIEW.next_stage = "s1.quality"` (the fan-in successor)
- [x] `pipeline/transition.py`: the fan-in enqueues the run's one QA job and sets `current_job_id` (also for a run S1.4
      parked without one); `record_quality`, `finish_quality`
- [x] `core/ffmpeg.py`: `fingerprint` / `encoding_binary` name the tool (ffmpeg or ffprobe), the same primitive
- [x] `pipeline/quality.py`: exact preview (G2), ffprobe + one decode (blackdetect, volumedetect), PASS / FAIL / ERROR
      with stable codes and integer metrics, identity `s1.qa/1` + profile + both tool fingerprints, reuse, cancellation,
      outcomes; handler registered
- [x] Tests (`tests/test_pipeline_quality.py`, 62): hand-over, PASS, each FAIL reason on real media, ERROR without
      repair, exact preview, account / run / tools, mixed / all failed / preview-failed items, reuse and identity,
      stale worker (record and finish), cancellation before / during / after the decode / before the finish / in the
      database, timeout, dead QA job -> STAGE_*, real worker end to end, parsers
- [x] The S1.4 boundary assertions (chain, declared handlers, "QUALITY_CHECKS with no job") now pin the S1.5 one
- [x] External review: Astra, BLOCK (a committed ERROR re-checked on a retry) fixed, then APPROVE
- [x] PR #24 CI (Ubuntu FFmpeg 6.1.1 passed the XOR-corrupted fixture): `s1.qa/2` with explicit
      `-err_detect bitstream+buffer+explode` + `-xerror` (S1.5-QA2); fixture unchanged
- [x] One approved diagnostic run (6.1.1 logs the decoder error but exits 0): final `s1.qa/2` adds a separate
      integrity pass at `-loglevel error`; CORRUPT_MEDIA iff rc != 0 or error-level stderr is non-empty (S1.5-QA2);
      the diagnostic file is removed
- [x] Windows CI judged the same corrupt file intact once: the integrity decoder is single-threaded
      (`-threads 1`, `decoder_threads` in the profile); a repeat test (10 corrupt, 5 valid) guards it
- [x] **Your review**: approved; PR #24 merged

# S1.4 вЂ” the `s1.preview` stage (DONE, PR #23, merged as `3a1c112`)

Scope (DECISIONS S1.4-*): branch `feat/s1-4-preview` from main `f953f0f`. The real `s1.preview` handler on the existing
primitives plus two fenced per-item moves (`transition.begin_preview`, `commit_preview`) and the success fan-in in
`reconcile_fanout`. No captions (S1.4-CAPTION), no Smart Reframe, no GPU encoder, no QA / publish handler, no change to
selection / ranking, no activation (finalize unchanged), no migration, no new dependency.

- [x] Audit of the existing contract (no preview format existed); decisions recorded first in `docs/DECISIONS.md`
      (S1.4-SCOPE, -FORMAT, -RANGE, -FRAMING, -CAPTION, -ASR, -INPUT, -KEY, -REUSE, -FENCE, -COMMIT, -CANCEL, -OUTCOMES,
      -FANIN, -REVIEW, -TESTS)
- [x] `core/ffmpeg.py`: `run` takes the job's cancel event, kills the whole tree on a cancel or a timeout, bounded drain;
      `core/process.py`: `descendants`
- [x] `pipeline/transition.py`: `begin_preview`, `owns_preview`, `commit_preview`; the S1.4-FANIN rule in
      `reconcile_fanout` (QUALITY_CHECKS, no job, never COMPLETED)
- [x] `pipeline/preview.py`: exact item and source (G2), range checks, producer key, reuse / demotion, CPU libx264 + AAC
      MP4 720x1280 with FIT_BLUR / CENTER, ffprobe validation, no-overwrite move, fenced commit, cancellation, outcomes;
      handler registered
- [x] Tests (`tests/test_pipeline_preview.py`, 100): input, lineage, producer key, reuse, argv, FFmpeg failures, timeout /
      cancel tree kill (incl. an orphaned descendant), stale worker, injected commit failures (SQLite triggers), move /
      G4 failures, cancellation before / during / after FFmpeg / after the move / after the commit, fan-in (real worker,
      mixed, cancelled, open, all failed), real-media acceptance (ffprobe, duration, same bytes on this build)
- [x] The four S1.3 assertions that pinned "no `s1.preview` handler" now pin the S1.4 boundary (S1.4-TESTS); exact
      `reconcile_fanout` results also assert `"fanned_in": []`
- [x] External review: Astra, BLOCK (orphaned-descendant pipe hang) fixed, then APPROVE with the residual as a warning
- [x] ChatGPT review: one REAL_BLOCKER (the FFmpeg build missing from the preview producer identity) fixed as
      S1.4-KEY (amended): `core.ffmpeg.fingerprint` in the key, computed before reuse; the other points accepted
      (S1.4-ADJUDICATION); a regression test for a run parked at QUALITY_CHECKS
- [x] ChatGPT second round: the fingerprint commits the executable's sha256 and the normalized `-version` text
      (cached per process, never per item); the dynamic-library limit accepted for v1
- [x] ChatGPT third round: a Chocolatey shim's target is fingerprinted, never the shim (`encoding_binary`); an
      unresolvable shim is FFMPEG_MISSING
- [ ] **Final approval-to-push**

# S1.3-C вЂ” `s1.rank`, ContentItems, fan-out and reconcile (DONE, PR #22, merged as `f953f0f`)

Scope (DECISIONS S1.3-C-*): branch `feat/s1-3c-rank-contentitems` from main `6ad238f`. The real `s1.rank` stage on the
existing primitives plus one new fenced move (`transition.fan_out`) and its maintenance rule (`reconcile_fanout`). No
change to the selection core, no new ranking rule, no `s1.preview` handler (S1.4), no render / QA / publish, no
activation (finalize unchanged), no migration, no new dependency.

- [x] Decisions recorded in `docs/DECISIONS.md` (S1.3-C-RANK, -K, -POOL-INPUT, -ITEMS, -CAPTION, -FANOUT, -RECONCILE,
      -OUTCOMES; -OUTCOMES and -POOL-INPUT refined after the Astra review)
- [x] `pipeline/select.py`: the expected TRANSCRIPT key and the pool identity check moved to module level, unchanged
- [x] `pipeline/transition.py`: `fan_out` (one fenced transaction), `reconcile_fanout`, the ItemsExist guard in
      `restart_stage_in`
- [x] `pipeline/rank.py`: frozen configuration checks, K, the exact expected pool, redirect / mismatch, `rank_pool`,
      cancellation checks, the fan-out; handler registered; `reconcile_fanout` in the maintenance tick
- [x] Tests (`tests/test_pipeline_rank.py`, 100): input pool, K, ContentItems, fan-out, fencing, cancellation, injected
      rollback (SQLite triggers), reconcile, caption preset, the real worker; the three assertions that pinned "no
      `s1.rank` handler" now pin the `s1.preview` boundary
- [x] Suites: rank + select + pipeline + selection + queue / model / worker 852 (before the last cancellation check);
      full with extras 1763 passed / 2 skipped; base (throw-away venv without extras) 1756 passed / 9 skipped; `git diff --check` clean
- [x] External review: Astra, four focused requests (fan-out: BLOCK from an abbreviation in my context, then APPROVE;
      reconcile_fanout: APPROVE; the stage: BLOCK on two points, the cancellation one fixed, the file-replacement one
      answered (outside the threat model), then APPROVE with that warning; the whole module: the same point, then
      APPROVE)
- [ ] **Your review** before push / PR

# S1.3-B вЂ” the `s1.select` stage (DONE, PR #21, merged as `6ad238f`)

Scope (DECISIONS S1.3-B-*): branch `feat/s1-3b-selection-stage` from main `5c7f06d`. The real `s1.select` stage on the
existing primitives (fenced begin / advance / fail / redirect, `producer_key`, G2 reuse, atomic write, G4 commit check).
No change to the selection core, no ContentItems, no fan-out / reconcile, no `s1.rank` handler, no render / preview /
QA / publish, no activation (finalize keeps its development snapshot), no migration, no new dependency.

- [x] Decisions recorded in `docs/DECISIONS.md` (S1.3-B-SUCCESSOR, -SNAPSHOT, -INPUT, -POOL-KEY, -REUSE, -OUTCOMES;
      -INPUT and -REUSE refined before the code: one logical pool per run, the repair hash from every earlier row)
- [x] `pipeline/select.py`: frozen selection snapshot (builder + checks), expected TRANSCRIPT, pool producer key, reuse /
      repair, cancellation checks, NO_ELIGIBLE_CANDIDATES, atomic write and fenced commit; handler registered
- [x] Tests (`tests/test_pipeline_select.py`, 63): frozen config, input artifact (incl. a real `s1.transcribe` output),
      scenes, deterministic bytes, reuse / repair, fencing, cancellation, NO_ELIGIBLE_CANDIDATES, error classes
- [x] Suites: targeted 63; pipeline + selection 629 (before the last 2 tests); full with extras 1663 passed / 2 skipped,
      base (throw-away venv without extras) 1656 passed / 9 skipped; `git diff --check` clean
- [x] External review: Astra (two full-context requests timed out at 120 s; a focused one: BLOCK on an orphan-sweep race
      that the real sweep rules exclude, plus a warning on lost-fence orphans, fixed; follow-up with the sweep rules:
      APPROVE)
- [x] Your review; pushed, PR #21 merged

# S1.3-A вЂ” pure deterministic selection / ranking core (DONE, PR #20, merged as `5c7f06d`)

Scope (DECISIONS S1.3-*): branch `feat/s1-3a-selection-core` from main `666cc94`. Only the pure core: no DB, no handler,
no queue / transition / ContentItem / fan-out change, no migration, no activation, no new dependency (stdlib only), no
edit of any existing production module (not `transcribe.py`). Later slices: S1.3-B (the `s1.select` stage), S1.3-C
(`s1.rank`, `transition.fan_out`, `reconcile_fanout`; blocked until a frozen `caption_preset_ref` exists), S1.3-D (real
acceptance, closes ASR-PKG-01 condition 6).

- [x] S1.3 decisions recorded in `docs/DECISIONS.md` (S1.3-SCOPE ... S1.3-RANK-PROVENANCE) and the implementation
      choices of this slice (S1.3-A-ASR-FLOOR, S1.3-A-POOL-SCHEMA, S1.3-A-SCORE; open for your review)
- [x] `configs/selection.toml` (integers only, `[meta] status = "PROVISIONAL"`) and `selection/config.py`: canonical
      payload, sha256 identity, loader from a supplied (frozen) payload
- [x] `selection/transcript_view.py`: validated view (NFC + casefold tokens, integer probabilities, optional scenes),
      label sanitiser, expected TRANSCRIPT producer key
- [x] `selection/boundaries.py`: word-gap boundary lattice (three levels), padding, thinning
- [x] `selection/cohesion.py`: integer TextTiling with document-frequency pseudo-stopwords, word rarity
- [x] `selection/windows.py`: window enumeration and the five hard exclusions (the `ASR_BELOW_FLOOR` counter is
      reserved and always 0: the floor is locked at 0, S1.3-A-REVIEW-FLOOR)
- [x] `selection/features.py`: 26 integer features, reason codes, scoring
- [x] `selection/pool.py`: NMS, pool identity and candidate ids, canonical bytes, strict validator
- [x] `selection/rank.py`: `rank_pool(pool, K)` with the prefix property
- [x] Determinism: repeat runs, `PYTHONHASHSEED`, key order, golden hash (Windows locally; **Ubuntu is proved by CI
      after the push**), static guards (no `random` / `numpy` / true division / float literals / `hash()` / set order)
- [x] Parity test of the expected TRANSCRIPT key against the real `transcribe` stage
- [x] Suites: 277 new selection tests (10 files); full suite with both extras 1549 passed / 2 skipped, base suite
      (separate venv, no extras) 1542 passed / 9 skipped (the previous 1272 / 1265 plus the 277); `git diff --check` clean
- [x] Review 2026-10-25 (ChatGPT: BLOCK before push) recorded in `docs/DECISIONS.md` (S1.3-A-REVIEW-*, S1.3-POOL-ID-RANK,
      S1.3-B-*)
- [x] BLOCKER 1: stdlib-only selection core (dataclass configuration, consumed-field TRANSCRIPT checks, key helper on
      plain data), import guard test (source AST and a fresh interpreter); the configuration identity is unchanged
- [x] BLOCKER 2: the pool identity commits to the rank algorithm; formula tests and golden hashes re-pinned (only the
      identity and the candidate ids changed: the rest of the golden pool is byte-identical to `1327d4a`)
- [x] BLOCKER 3: a non-zero `asr_floor_permille` is refused (`SelectionConfigError`); the counter stays, always 0
- [x] WARNING: points pinned as `sign(p) * (abs(p) // 1000)`; negative non-divisible products tested
- [x] Local checks after the fixes: 328 selection tests (10 files) incl. the determinism child processes, the
      stdlib-only import guard and the parity tests; full suite with both extras 1600 passed / 2 skipped, base suite
      (throw-away venv without extras) 1593 passed / 9 skipped; `git diff --check` clean
- [ ] **Your review** before push / PR

# S1.2c-B вЂ” faster-whisper backend, `s1.transcribe` handler, GPU admission, cancellation kill (DONE, PR #19, merged as `666cc94`)

Scope (DECISIONS S1.2c-B-*): branch `feat/s1-2c-b-transcribe` from main `28c0f99`. ChatGPT: APPROVE WITH REQUIRED
CHANGES (TAINT, CANCEL, REJECTED, DETERMINISM). No package, no migration, no activation, no paid `rank_ai`, no S1.3,
no AR-4 harness.

- [x] B1 deterministic backend: ASR_AUDIO reader (`asr/audio.py`), explicit decoding configuration (`configs/asr.toml`,
      `asr/config.py`, `asr/types.py`), `FasterWhisperBackend` (lazy, local-only, integer Вµs, type-based error
      classification, poisoned GPU state), document vs diagnostics (`asr/transcript.py`); focused tests
      (`test_asr_faster_whisper_backend.py`; the real CPU engine in child processes: offline, repeatable)
- [x] B2 GPU admission / fallback: structured lock outcome + bounded VRAM read (`workers/gpu_lock.py`,
      `workers/context.py`), `admit_gpu` + `gpu_taint` (`asr/device.py`); decision-table tests, the taint rows produced
      by the real queue operations (`test_asr_gpu_admission.py`)
- [x] B3 `s1.transcribe` handler + registration (`pipeline/transcribe.py`, `workers/handlers.py`): begin / reuse / G2,
      ASR_AUDIO redirect, model validation, progress + deadline, VAD, transcription, AR-1 / guard / G12, atomic
      publication, fenced advance, failure / retry / redirect, account isolation; handler tests
      (`test_pipeline_transcribe.py`, real tiny models prepared by prepare-model)
- [x] B4 one-shot native exit (`workers/runner.py`) + guarded cancellation kill (`workers/watchdog.py`); watchdog,
      reconcile, crash / stall / reclaim tests (`test_asr_runtime.py`, `native_exit_driver.py`)
- [x] Affected suites 846 / 2 skipped; full suite with both extras 1272 / 2 skipped, without them 1265 / 9 skipped;
      `git diff --check` clean
- [x] Independent review of packages A (B1 + B2) and B (B3 + B4), not Opus (DECISIONS S1.2c-B-REVIEW): Gemini 4 Argon
      APPROVE, 0 blockers (Q1 no defect, Q2 accepted contract); GPT-6 Astra DEGRADED_TIMEOUT, no further Astra review
- [x] AR-4 validation (DECISIONS S1.2c-AR4): one natural ~60 min OWN source in an isolated benchmark root; R1 / R2
      GPU_TURBO_FP16 byte-identical, R3 GPU_SMALL_FP16, R4 / R5 CPU_SMALL_INT8 4 / 8 threads; offline, no watchdog
      action, clean one-shot exits; timing settings unchanged; harness kept outside the repository: PASS
- [x] **Your review**: approved; PR #19 merged

# S1.2c-A вЂ” ASR packages, GPU runtime, model preparation, real GPU probe (DONE, PR #18, merged as `28c0f99`)

Scope (DECISIONS S1.2c-*): branch `feat/s1-2c-asr-runtime` from main `13caed0`. No `s1.transcribe` handler, no
activation, no paid `rank_ai`, no queue / worker redesign, no migration.

- [x] Extras `asr` / `asr-gpu` in `pyproject.toml`, `uv.lock` (+19 packages, 0 changed); a plain `uv sync --locked`
      installs neither (S1.2c-PINS)
- [x] Windows cuBLAS runtime: pinned wheel by metadata, absolute-path preload, typed errors (`asr/gpu_runtime.py`)
- [x] Complete model pins, required files, `validate_model_directory` (`asr/models.py`, `configs/asr.toml`)
- [x] `factory asr prepare-model <role> --from-dir DIR | --download`: staged, verified, atomic (`asr/prepare_model.py`)
- [x] Real GPU probe, one bounded attempt (`workers/probe_child.py`); allowlist + CUBLAS_MISSING; non-blocking GPU
      lock, a skipped cycle stores nothing (`workers/gpu_lock.py`, `workers/gpu_probe.py`); `factory asr probe`
- [x] Tests (`test_asr_gpu_runtime.py`, `test_asr_prepare_model.py`, `test_asr_probe.py`, updated S1.2a / S1.2b
      tests); full suite without extras and with both extras
- [x] Laptop: both extras installed, small prepared from the preflight copy, real probe USABLE on the RTX 3060
- [x] NVRTC accepted as a transitive dependency of the pinned cuBLAS wheel only (DECISIONS S1.2c-NVRTC)
- [x] Independent review, adjudicated and fixed (DECISIONS S1.2c-REVIEW1): bounded free-VRAM read in the probe;
      --from-dir source checked, sized, hashed and copied through one open handle; Astra delta re-review APPROVE
- [x] Gemini 4 Argon review (WEB package of the current code): APPROVE 0/0
- [x] **Your review** before commit / push / PR
- Next: S1.2c-B (faster-whisper backend, `s1.transcribe` handler and registration, free-VRAM admission, turbo
  preparation, AR-4)

# S1.2b вЂ” ASR runtime safety / worker lifecycle (DONE, PR #17, merged as `13caed0`)

Scope: branch `feat/s1-2b-asr-runtime-safety` from main `ab4ea7a`. No ASR package, no model download, no handler
registration, no activation, no queue redesign, no migration. The stage set is data (`workers/asr_runtime.py`).

- [x] CPU one-shot: a worker exits after one job of `ONE_SHOT_STAGES`; other CPU jobs unchanged (`workers/runner.py`)
- [x] Atomic `progress.json` channel with the execution's identity, conservative judging (`workers/progress.py`)
- [x] Watchdog G7: observe, then re-verify job / lease / worker / PID+create time / run / progress before killing (`workers/watchdog.py`)
- [x] Supervisor kill through the slot's Job Object, reap without backoff (`workers/supervisor.py`)
- [x] Windows sleep prevention behind an abstraction, restored in `finally` (`workers/power.py`)
- [x] GPU probe G11 outside any worker: separate process, timeout, tree kill, normalised record (`workers/gpu_probe.py`, `probe_child.py`)
- [x] Markers: `ASR_STALLED` (watchdog), `WORKER_STOPPED` (recovery, `stage_prefixes`), `GPU_DISABLED` (maintenance)
- [x] Tests (`tests/test_asr_runtime.py`, `tests/probe_diag.py`); full suite
- [x] **Your review** before commit / push / PR
- Later: S1.2c (real encode probe body, dependency / GPU preflight, packages, backend, prepare-model, handler, AR-4)

# S1.2a вЂ” ASR domain foundation (DONE, PR #16, merged as `ab4ea7a`)

Scope (DECISIONS S1.2-SPLIT): branch `feat/s1-2a-asr-foundation` from main `87a38d6`. No ASR package, no model
download, no handler registration, no activation, no queue redesign, no schema change.

- [x] `configs/asr.toml` (profiles, model pins, provisional G12 / AR-1 / guard constants) + strict loader (`asr/config.py`)
- [x] Local model validation without a download, incomplete pins refused (`asr/models.py`)
- [x] Backend boundary, error types, failure policy FAIL / RETRY / REPIN (`asr/backend.py`)
- [x] AR-1 word sanitisation and the hallucination guard (`asr/words.py`)
- [x] G12 coverage planning and bounded recovery over the boundary (`asr/coverage.py`)
- [x] TRANSCRIPT schema, validation, canonical bytes, G8 producer key (`asr/transcript.py`)
- [x] Device / profile selection and GPU probe record (`asr/device.py`)
- [x] Append-only re-pin history in the run snapshot (`asr/snapshot.py`)
- [x] Shared artifact helpers incl. G2 (`pipeline/artifacts.py`); `s1.prepare` uses them
- [x] `transition.redirect` / `restart_stage_in` (G1), `est_vram_mb` on the next job, reconcile outcome precedence
- [x] Tests; full suite
- [x] **Your review** before commit / push / PR
- Later: S1.2b (CPU one-shot mode, watchdog G7, sleep prevention, GPU probe G11, writers of the WORKER_STOPPED /
  GPU_DISABLED / ASR_STALLED `last_error` markers), S1.2c (dependency / GPU preflight, packages, backend, prepare-model,
  handler, AR-4)

# S1.1d вЂ” S1.1 maintenance closeout (IN PROGRESS)

Scope: branch `feat/s1-1d-maintenance-closeout` from main `39c2b07`. Maintenance only; activation stays deferred
(DECISIONS S1-DEFERRED-ACTIVATION, F1 open). No schema, API or dependency change.

- [x] S1 housekeeping in the existing supervisor maintenance tick (`discovery/maintenance.Maintenance.tick` calls
      `pipeline/maintenance.run_once`; no second scheduler): N3 reconciliation every maintenance interval
- [x] Staging sweep (plan В§6.4): RESERVED / FAILED / STAGED uploads past the staging TTL; the staged `.bin` of an
      upload the database shows finalized; stray staging files past the TTL (F2)
- [x] Orphan sweep (plan В§6.4 + G4): unreferenced `src/` files only past the TTL and the upload's own expiry;
      unreferenced `runs/<run>/` files only when the run is terminal or holds no LEASED / RUNNING job (by
      `pipeline_id` or `current_job_id`, read under BEGIN IMMEDIATE; the unlink follows) and the file is older
      than the lease timeout; S1 attempt directories no held lease
      owns. The database and the TTL margins decide; the API's upload locks are never consulted (F2)
- [x] F3: the upload abort cleanup runs under an AnyIO shielded cancel scope; the cancellation still propagates
- [x] SCENES reuse is sha256-checked like ASR_AUDIO (method `none` still never reused)
- [x] CI installs FFmpeg (Ubuntu apt, Windows Chocolatey), points `FACTORY_FFMPEG_DIR` at it, checks discovery,
      and sets `FACTORY_REQUIRE_FFMPEG=1` so the media tests fail instead of skipping without it
- [x] Tests (`tests/test_pipeline_maintenance.py`); full suite
- [x] Local architect + critical-reviewer review before commit (both APPROVE WITH REQUIRED FIXES; fixed: a
      malformed manifest or vanished directory no longer stops the sweep for other accounts; the manifest is
      removed only after its data files; `current_job_id` counts as holding a run; a failing abort cleanup
      never replaces the cancellation; both APPROVE on re-check)
- [ ] Follow-ups noted by the reviewers (later slice): attempt-dir sweep keeps only the token dir of a held
      job (contract for future stages); `staging_finalize_margin_s` allows 0; one bad manifest fails every
      `reserve` (ingest); staging `*.json.tmp` leftovers are not swept; Windows CI uses Chocolatey shims
- [ ] Green CI on both OSes with real FFmpeg (Ubuntu apt FFmpeg 6.1 rotation fallback unverified locally)
- [ ] **Your review** before commit / push / PR

# S1.1c вЂ” s1.prepare handler and stage transition infrastructure (DONE, PR #14, merged as `39c2b07`)

Scope (DECISIONS S1-DEFERRED-ACTIVATION): branch `feat/s1-1c-prepare-stage-infra` from main `bf0f1d5`. Handlers are
built and merged one by one; production finalize still enqueues no `s1.*` job (F1 stays open until activation).

- [x] Static S1 stage contract (code): job stage, key format, resource class, run stage, next stage
- [x] Fenced sequential transition (plan В§5.2): fenced begin, one fenced commit that writes the outputs, enqueues the
      next stage under its plan key and moves `current_job_id`; a stale or replayed attempt writes nothing
- [x] `s1.prepare` (plan В§5.1, В§5.6, В§5.7, В§9): source checks, ffprobe `media_info`, ASR_AUDIO (16 kHz mono WAV
      aligned to SOURCE 0), SCENES via FFmpeg `scdet` with the plan's fallbacks; enqueues `s1.transcribe`
- [x] N3 serial reconciliation (plan В§15 + N3) as a callable, fenced, idempotent rule; scheduling comes with the
      maintenance slice
- [x] Handler imports stay free of the ASR / CUDA runtime (load_handlers works without it)
- [x] Tests; full suite
- [x] Local architect + critical-reviewer review before commit (both APPROVE WITH REQUIRED FIXES; fixes applied;
      both APPROVE on re-check)
- [x] **Your review**: approved; PR #14 merged

Next slices (planned):
- S1.1d: G4 orphan sweep and staging TTL sweep (F2), F3 cancellation cleanup, scheduling of the N3 rule.
- S1.2 transcribe, S1.3 select / rank, S1.4 previews; then the activation PR (F1).

Implementation notes (slice refinements, PD-SLICES):
- The transcribe worker class comes from `config_snapshot["asr"]["device"]` (`stages.run_resource_class`). A run
  without it (every pre-activation run) is refused by `s1.prepare` with RUN_CONFIG_INVALID.
- Domain outcome codes of `s1.prepare`: SOURCE_MISSING, SOURCE_CORRUPTED, MEDIA_CORRUPTED, MEDIA_UNSUPPORTED (no
  video or no audio stream), FFMPEG_MISSING, RUN_CONFIG_INVALID, DISK_FULL (after one transient retry, plan В§6.4).
  The UI needs a message for each before activation. Reconciliation codes: DECISIONS S1-PREPARE-NOTES.
- ASR_AUDIO uses `aresample=16000:async=1:first_pts=0`: sample n is SOURCE time n/16000, gaps inside the stream
  stay silent. A scene-detection timeout records scenes as `none` (scenes are optional, plan В§9); a `none` result is
  never reused. ASR_AUDIO is re-hashed before reuse.
- `advance` is for the declared serial successor only. S1.2's G1 redirects (missing ASR_AUDIO -> prepare,
  GPU -> CPU) need their own fenced primitive that, in one transaction, raises `retry_generation`, rewrites
  `asr.device` for a device switch, enqueues the redirected stage and moves `current_job_id`.
- Long FFmpeg runs do not poll the cancel flag; cancellation relies on the plan В§7.3 kill path (one-job process).
- Accepted: the DISK_FULL rule retries only on the job's first attempt (`lease.attempt`), so a disk failure on a later
  attempt (after an unrelated failure) fails the run at once; `retry_run` recovers it. The disk check measures the
  temp volume, which holds `data/media` too in the default layout.
- FFmpeg media tests are skipped where FFmpeg is absent (CI today); `media_info_from_probe` is covered by canned
  ffprobe JSON tests that need no FFmpeg.

# S1.1b вЂ” Local source upload and finalize (DONE, PR #13, merged as `bf0f1d5`)

Scope: reserve -> stream the raw bytes to staging -> finalize ("Start processing") into an immutable SOURCE_LOCAL
artifact and a QUEUED PipelineRun (S1 plan В§4, В§6.1вЂ“В§6.3; G5, N5). Branch `feat/s1-1b-upload-finalize` from main
`066c037`. No `s1.prepare`, FFmpeg, ASR, selector, preview, sweep or UI work; no job is enqueued yet.

- [x] `move_no_overwrite` (os.rename / POSIX link; retries PermissionError only; FileExistsError is final)
- [x] Reserve: size limit, disk check (critical threshold, 1.2 x (size + outstanding reservations)), manifest
- [x] Upload: streamed body, exclusive `.part`, hashed while written, fsync, `.part` -> `.bin` without overwrite
- [x] Cancel (N5): idempotent, under the upload's lock; refused once finalized; never touches `src/`
- [x] Finalize: replay by Idempotency-Key, refused second finalize per upload, file-first move, one short
      BEGIN IMMEDIATE transaction; new sha256 -> attested source (version 1); known sha256 -> confirm current
      rights only (compare-and-set); G5 restore of a missing source file, audited, rights unchanged
- [x] Rights attestation per PD-RIGHTSEVIDENCE (whitespace-only text refused)
- [x] Tests: `tests/test_pipeline_ingest.py`, including real threads for concurrent finalize, a real Windows
      sharing violation and a 256 MiB streamed upload through the running server
- [x] Local architect + critical-reviewer review before commit (both APPROVE WITH REQUIRED FIXES; fixes applied;
      both APPROVE on re-check)
- [x] **Your review**: approved; PR #13 merged (with the cross-platform path fix)

Implementation notes (slice refinements, PD-SLICES):
- Finalize creates the run QUEUED with `current_job_id` NULL and enqueues nothing. The activation PR (F1) adds the
  `s1.prepare` enqueue and sets `current_job_id` inside both finalize transactions, with a test that no QUEUED run
  has a NULL `current_job_id` after finalize. Runs created by S1.1b are development data only: cancel them or
  reset the development database; there is no requeue path for them.
- `config_snapshot` is written at creation and afterwards rewritten only inside fenced or person transitions
  (plan В§5.4 retry with settings, В§5.5 device switch / re-pin). S1.1b writes only the inputs it knows (`schema: 1`,
  development runs); the activation PR's finalize writes the full plan В§3.1 snapshot at creation.
- A confirmation without `expected_rights_version` is refused with 409 `DUPLICATE` and the current attestation
  (plan В§4). Before a duplicate upload's own copy is deleted, the stored source file is re-hashed (sha256 is the
  identity); a mismatch is `SOURCE_CORRUPTED` and the staged copy is kept.
- Abandoned RESERVED uploads stop counting in the disk check at the staging TTL.
- The memory-flat upload check runs with 256 MiB through the real server (stand-in for the plan's 2 GB check).
- When an identical new file loses the race to another upload, its moved bytes go back to staging (rather than
  being deleted as plan В§6.3 words it), so the same upload can confirm the existing source.
- Source files are named by upload id (`src/<upload_id><ext>`, plan В§3.2); the sha256 is the identity used for
  deduplication. Extensions come from an allowlist, otherwise `.bin`.

Follow-ups (approved with the S1.1b commit; not implemented here):
- [ ] F1 (activation PR, after the deterministic chain is complete; DECISIONS S1-DEFERRED-ACTIVATION): enqueue
      `s1.prepare` and set `current_job_id` in the same transaction as the
      PipelineRun is created / updated, in BOTH finalize paths (new source and confirmed existing source). After
      that slice, for normal S1 runs: `state = 'QUEUED'` implies `current_job_id IS NOT NULL`. Finalize must also
      write `config_snapshot.asr.device` (GPU or CPU, plan В§5.5), and the N3 rule must be scheduled (S1.1d)
      before activation. Rows from S1.1b with
      `state = 'QUEUED' AND current_job_id IS NULL` are development-only data, never executable production runs.
- [x] F2 (before closing S1.1; done in S1.1d): the G4 orphan sweep and the staging TTL sweep. They decide with the TTL / margin
      rules and a database `source_upload_id` check; the process-local upload locks are not an authority for them.
- [x] F3 (low; done in S1.1d): shield the `abort_stage` cleanup in `pipeline_runs.py` against ASGI task cancellation
      (`asyncio.CancelledError`), e.g. with an AnyIO shielded cancel scope. Non-blocking: a leftover `.part` is
      detected on the next transfer and is never mistaken for a completed upload.

# S1.1a вЂ” Implementation branch + migration 0006 (DONE, PR #12, merged as `066c037`)

Scope: schema only, for wedge slice S1 File в†’ Suggestions. Branch `feat/s1-1-schema-0006` from main `301bead`.
Technical baseline: S1 Technical Plan Revision 6 (frozen; N1вЂ“N12, G1вЂ“G12, AR-1вЂ¦AR-4; kept outside the repository).
Decisions: PD-PERSIST, PD-CLIPSELECTION, PD-RIGHTSEVIDENCE, ASR-PKG-01. No API, worker stage, ASR dependency,
sweep or UI work here; that is the later S1.1 upload / prepare work.

## Migration 0006 (plan В§3, В§21)
- [x] G6: for SQLite the migration environment turns `foreign_keys` off on the DBAPI connection before any
      migration transaction, runs `PRAGMA foreign_key_check` inside each revision's transaction (a violation rolls
      that revision back) and turns it on again afterwards; app runtime connections keep `foreign_keys=ON`
- [x] `pipeline_runs` (nullable `source_upload_id` with a named UNIQUE (account_id, source_upload_id); `state` wide
      enough for every approved state name, N11)
- [x] `artifacts` (partial UNIQUE (pipeline_run_id, producer_key) WHERE pipeline_run_id IS NOT NULL AND
      state = 'COMPLETE'; partial UNIQUE (account_id, sha256) for COMPLETE sources; NULL-safe rights CHECKs)
- [x] `content_items`
- [x] `ai_calls` rebuild: `pipeline_run_id`, STORED generated `owner_key`, three-branch NULL-safe `one_owner`, indexes
- [x] `ix_jobs_pipeline_id`
- [x] Downgrade refused while S1 rows exist; clean downgrade otherwise

## ORM (plan В§3)
- [x] `PipelineRun`, `Artifact`, `ContentItem` models; `AICall.pipeline_run_id`; `owner_key` mapped as
      `Computed(..., persisted=True)` (G10)

## Tests
- [x] Upgrade 0005 в†’ 0006 with data: non-NULL `source_scores.ai_call_id` survives; `foreign_key_check` clean (G6)
- [x] Injected mid-migration failure leaves the 0005 schema and data intact (G6)
- [x] Partial index predicates survive upgrade and reflection (G9)
- [x] `source_upload_id` NULL / duplicate rules; producer uniqueness COMPLETE-only; rights CHECK matrix
- [x] `owner_key` generated by SQLite; full `one_owner` matrix; Discovery ORM inserts unchanged (G10)
- [x] State width (N11); `ix_jobs_pipeline_id`; downgrade refusal and clean downgrade

## Implementation notes for the next S1 work (not decisions; slice refinements, PD-SLICES)
- Enumerations fixed by 0006 that the plan left open: content item `preview_state` adds READY; the run state
  keeps the plan name `AWAITING_PAID_AI_APPROVAL`; `artifacts.artifact_class` lists only the S1 classes. Adding
  a class (e.g. the S2 approval render) rebuilds `artifacts`: keep its partial unique indexes (G9) and run it
  with the G6 environment.
- Any later batch rebuild of `ai_calls` must drop `owner_key` and add it back with the same
  `Computed(..., persisted=True)` in that batch (Alembic copies a generated column like a plain one);
  `tests/test_migration_0006.py` pins the failure and the pattern.
- The FKs between `pipeline_runs`, `artifacts` and `content_items` are not deferrable and the models have no
  relationships: write in dependency order (source artifact, run, run artifacts, content item, preview
  artifact, then the item's `suggestion_preview_artifact_id`).
- Rights text CHECKs treat spaces, tabs and line breaks as empty; the API still validates first.
- Migrations run with SQLite `foreign_keys` OFF and a `foreign_key_check` per revision (G6); offline
  (`--sql`) generation has no such guard and must not be used for 0006.
- The PostgreSQL path of 0006 is untested (plan В§21 step 7); its rights CHECKs use SQLite `char()`, which
  PostgreSQL spells `chr()`, so the blank-character set must become dialect-specific there.
- Plan question for the owner before S1.3: В§15 cancel marks items FAILED `CANCELLED`, but В§3.3 has no item
  error-code column.

## Verification
- [x] Targeted migration / schema tests, Discovery regression (`tests/test_ai.py`), full backend suite
- [x] Local architect + critical-reviewer review before commit (both APPROVE WITH REQUIRED FIXES; fixes applied)
- [ ] **Your review** before commit / push / PR

# Phase 5 вЂ” Discovery Foundation (CLOSED)

Scope (DECISIONS FA-P5SCOPE, user brief of 2026-10-06): YouTube only, DiscoveryIntent CLIP_SOURCE only, search and
metadata only. Branch `claude/phase-5-discovery-foundation-s67ke8` from main `2770530`, merged into main with PR #7 on
2026-10-12 (merge commit `97734cc`). Phase 5 is closed (DECISIONS P5-CLOSE). Phase 6 is not started. Decisions: DECISIONS P5-*.

## 1. AI foundation (spec В§45, В§45B, В§91A, В§126, В§140, В§156)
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

## 2. Discovery data (spec В§18A, В§14A, В§122A)
- [x] Migration 0005: discovery_profiles, discovery_runs, discovery_events, sources (factory-wide), source_metric_snapshots,
      source_scores, quota_ledger; `version` on mutable rows; `ai_calls` run ownership
- [x] One score of a kind per source and run: `uq_source_scores_run_source_kind` (P5-SCORE-UNIQ)
- [x] Upgrade from 0004 keeps data (legacy `ai_calls` rows become GLOBAL); downgrade back to 0004

## 3. YouTube SourceProvider (spec В§29A)
- [x] `search.list` + `videos.list` + `channels.list` / `playlistItems.list` (channel baseline) only; no download, no scraping
- [x] API key in Windows Credential Manager (`factory youtube set-key`) or `YOUTUBE_API_KEY`; never logged or returned
- [x] Provider errors mapped to Factory codes; provider text never shown; pagination and fan-out bounded by config
- [x] Fixture mode (`FACTORY_YOUTUBE_FIXTURE_FILE`) for tests, e2e and CI: no network, no quota

## 4. Quota ledger (spec В§29A, В§101)
- [x] Ledger row per call, reserved before the call; Google quota day (Pacific) vs the Factory allowance
- [x] Quota facts re-verified against Google's documentation on 2026-10-12 (P5-QUOTA-VERIFIED)
- [x] Daily search allowance 100, per-profile allocation (sum over active profiles <= allowance), hard stop
- [x] Provider quota exhaustion (quotaExceeded) stops the run and blocks that bucket until the quota day ends
- [x] Search checkpoint after every search call: a retry repeats at most the call that was out, and none once the results are written; no start when the metadata units are used up; a cancelled run books nothing

## 5. Retention (spec В§29A Route A)
- [x] Snapshots at retain_until (observed_at + 30 days), scores at expires_at, Source metadata and licence evidence at
      refresh_due_at; runs, events, ledger and `ai_calls` kept; hourly purge job + `factory discovery retention`

## 6. Source-level dedup (spec В§26)
- [x] Unique (provider, external_id), canonical URL; concurrent upsert race test

## 7. Rights metadata (spec В§32)
- [x] Provider licence stored as evidence; rights status UNKNOWN on every Source; nothing sets OWN / LICENSED

## 8. Ranking (spec В§14A)
- [x] CHANNEL_OUTLIER and VELOCITY (deterministic), NICHE_RELEVANCE and SHORT_POTENTIAL (AI, metadata only)
- [x] `ranking-v2`: VELOCITY compares only uploads of a similar age; AI scores stored per batch
- [x] Levels + reasons + provenance; insufficient evidence instead of a number; no virality probability
- [x] Levels with reasons fit Route A: your decision of 2026-10-11 (DECISIONS P5-LEVELS)

## 9. Discovery UI (spec В§161, В§7)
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
slices S1 File в†’ Suggestions, S2 Review, S3 YouTube, S4 Results (S5 Watch Folder optional, after S1вЂ“S4). S1 starts
only from verified main, on your go; its checklist goes here then.

S1 order constraints (not a task list):
- A dependency / environment spike comes first, before any S1 dependency is approved (PD-PKG).
- The deterministic S1 path works end to end first.
- Paid `CLIP_SELECTION` only after the `ai_calls` PIPELINE_RUN owner / fencing fix is tested and every paid-AI gate
  in PD-CLIPSELECTION holds.

Compatibility note (not a task list): the approved policy PD-RIGHTSREVIEW is stricter than parts of the current
runtime/UI wording. Before any wedge publication path becomes usable, reconcile the backend/UI wording and behaviour so
UNKNOWN rights can never be published merely through a manual approval. Known references today (not changed now):
`factory/backend/config/models.py` around lines 103вЂ“105 (validator comment and error text); the rights/review copy in
`frontend/src/i18n/en.ts` / `ru.ts` (`rightsText`, `rightsTip`, `unknownRights`, `rightsUnknown`, the Security
`rights` card). As of 2026-10-13 no code path publishes anything: no publish handler, no approval endpoint, and the
Content Inspector's approve button is a disabled DEMO placeholder.

## Not in Phase 5 (by design)
yt-dlp, media download, Whisper / ASR, clipping, rendering, publishing, Characters, Viral Remake, GenerationRecipe,
MediaGenerationProvider, ContentPattern, Copilot, MCP, monetization, analytics learning loop, any second Source provider.

# Phase 4.2 вЂ” Pre-Phase 5 closeout (CLOSED)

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

# Phase 4 вЂ” Web Control Center

Goal (report section AL + the user's Phase 4 brief): a polished local Control Center on 127.0.0.1 that shows what the
factory is doing, edits discovery, reflects the real queue and workers, and lays out every later section.

## Backend (no change to the Phase 1вЂ“3 architecture)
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
- [x] Python tests (Phase 2вЂ“3 unchanged + 28 API tests)
- [x] Frontend typecheck + production build
- [x] Playwright e2e: 10 flows (dashboard, account switch, discovery modes, save, manual search, queue, STOP, library, all sections, mobile nav)
- [x] Visual review of rendered pages at 1440 / 1280 / 820 / 390 px, defects fixed
- [x] CI green (Windows + Linux tests, web UI build + e2e)
- [ ] **Your review in the browser on the laptop**

## Not in Phase 4 (by design)
Discovery runs (Search now, Dry run, Start autopilot) are Phase 5; the buttons exist and say so. Content, analytics and
costs have no data until their phases; nothing is invented to fill them.

# Phase 4.1 вЂ” Final polish before merge

## Localization
- [x] Lightweight typed i18n (`frontend/src/i18n`): `en.ts` defines the shape, `ru.ts` must match it at compile time
- [x] Russian default, English optional; Settings в†’ Interface в†’ Language, persisted by the backend (`/api/ui/preferences`)
- [x] All user-facing text translated; technical names (CPU, VRAM, FFmpeg, API, model IDs, вЂ¦) and logs stay as is
- [x] Canonical values (modes, job states, stage IDs) mapped for display only; API and database unchanged
- [x] Discovery: "РЇР·С‹Рє РёСЃС‚РѕС‡РЅРёРєРѕРІ" is the content language, independent of the UI language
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
- [x] Python tests (126, Phase 2вЂ“3 unchanged)
- [x] Frontend typecheck + build
- [x] Playwright e2e: 17 (11 English flows + 6 localization checks)
- [ ] CI green
- [ ] **Your review in the browser on the laptop**


### S2.2A local engineering acceptance — 2026-11-07

- [x] Fresh B/U inspection: 31 / 57 dirty entries, common HEAD 9e69a4006eea1e7fbed92e77a6f0164933bd236c;
      all tracked/untracked Backend source and original index saved in a SHA-verified recovery checkpoint.
- [x] Minimal EditDocument repair: reject boolean schema, numeric caption flags and non-hex bound SHA.
      Five new rejection regressions reproduced the defect; one compatibility case preserves valid canonical
      identity (including integral JSON schema 1.0). Recipe, producer identity and render profile /1 unchanged.
- [x] Fresh local Windows checks: safety baseline 20 passed; targeted 72 passed; full backend 2134 passed /
      3 skipped. The isolated-data ASR skip passed separately with a verified copy of the existing model;
      runtime/model validation and VAD on silence only, not natural-speech decode. Two Windows symlink cases
      remain skipped for privilege. No external/provider requests, no weakened tests or new suppressions.
- [x] R1/T1/T2/T3/A1/late-winner regressions passed. AST/diff and bounded OpenAPI/request-schema checks passed.
      No formal spec-validator/typecheck tooling installed; no Linux/CI or natural-media E2E claim. UI untouched.
- At this checkpoint, Council acceptance, focused reviews, hosted CI and owner review were still pending.
  The [final acceptance](DECISIONS.md#2026-11-11--s22a-final-acceptance) records their disposition.
- Evidence: external engineering run S22A-20261107T162921Z, S22A_ENGINEERING_ACCEPTANCE.md and manifests.

### S1 Activation F1 — 2026-11-07

- [x] Owner-authorized implementation: both finalize transactions create run + s1.prepare + current_job_id atomically.
- [x] New runs freeze complete ASR configuration by value/SHA; existing ASR policy, pins/history and old snapshots preserved.
- [x] Replay, rights CAS, account scoping, model readiness, failure rollback and interrupted-process recovery regressions.
- [x] API → real FFmpeg prepare handoff on generated synthetic media; cancellation/reconciliation checked.
- [x] 42 new F1 regression cases pass in targeted checks; existing ingest 73 passed. No ASR speech-inference claim.
- [x] Full Windows backend suite: 2176 passed / 3 skipped (2 symlink privileges, 1 optional real-ASR model absent
      in isolated test store). All 53 test files covered exactly once; all 42 F1 cases passed. No failures/errors.
- [x] AST of 207 Python files and git diff --check passed; no new suppressions. External/provider requests: 0.
- [x] Final preservation: both HEAD/branches/indexes unchanged; UI 57 entries and all 313 files unchanged.
      Backend original 32 dirty entries preserved; current 44 entries contain the bounded F1 changes.
- [ ] Next: S1 Activation F2 — controlled natural-speech OWN/LICENSED media acceptance through the deterministic chain,
      local model readiness and failure/restart checks, before separately authorized Backend/Review UI reconciliation.
- S2.2A acceptance was still pending at the F1 checkpoint.

Recovery checkpoint and execution evidence: C:/Users/agai2/.codex/engineering_runs/F1-20261107T173225Z/.
No UI edits, package installation, Council/API calls, commit, push, merge or deployment are part of F1.


### S1 Activation F2 — real-media CPU acceptance, 2026-11-07 UTC

- [x] Owner-authorized 59m56s natural-speech video processed through the official isolated upload/API/supervisor S1 chain.
      CPU_SMALL_INT8: COMPLETED, 549 segments / 10227 words, English; five READY/PASS previews.
      Actual finalize-to-terminal 1838.506 s; ASR 1592.203 s (RTF 0.4427).
- [x] Actual artifact SHA/size, transcript schema/canonical timestamps, frozen provenance, ranking and QA identities verified.
      Terminal replay and six concurrent finalize replays created no duplicate runs/jobs/artifacts.
- [x] Separate real-media cancellation and actual CPU-worker crash/recovery checked; same ASR job retried once under a new lease.
      Cancellation yields FAILED/STAGE_CANCELLED; no exactly-once or full application/OS restart claim.
- [x] Existing Small model and isolated copies verified by full pinned SHA; CUDA readiness probe passed.
      No package/model download, provider request, source-code fix or Review UI change.
- [ ] Full GPU ASR pending: pinned Turbo model is absent. Existing CPU route remains usable; ASR policy unchanged.
- [ ] Audible/perceptual acceptance pending, including UNCOVERED_VAD_SPAN at SOURCE 984.540–986.096 s.
      Selected clips do not overlap the warning; speech-duration coverage 0.962079 is not transcription accuracy.
- S2.2A acceptance was still pending at the F2 checkpoint. Approval, render and publication remained subject to their own gates.

Evidence: C:/Users/agai2/.codex/engineering_runs/F2-20261107T182103Z/F2_ENGINEERING_ACCEPTANCE.md.
Fresh recovery preserves 301 Backend files and the index/diffs; all pre-existing dirty work is retained.
Next bounded recommendation: obtain the already-pinned Turbo from an approved local source (or separately authorize
its explicit model download), then verify GPU real-media operation. Do not silently substitute a model or start this phase.
No commit, push, merge, deployment or Council call.

### Daily one-off assembly through Review — 2026-12-11

- [x] Bind the exact local assembly job to a prepared assignment after validating every accepted take and recorded line against its frozen storyboard.
- [x] Expose the opt-in from Daily and use the existing queue, current-rights checks, Review handoff and master QA.
- [x] Validate duplicate start, worker reclaim and a later storyboard revision on the pinned assembly. Replay the real Mira release with the three accepted GPU takes and exact WAVs in the browser.

### Server video rehearsal — 2026-12-28

- [x] Pin an offline server profile per account and reuse the existing Studio dispatch and Review path.
- [x] Test normal execution, restart and uncertain creation in the API and UI layers.
- [ ] Verify the packaged candidate on two accounts and record the precise result on its PR.
- [ ] Compare the fixture to the owner's actual server protocol and access policy once available.
