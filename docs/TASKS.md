# Phase 3 — Queue, leases, workers, GPU lock

Goal (report section AL): queue + leases + Job Objects + GPU mutex. The "kill the worker" fault tests pass.
Design: report sections C, Q, S, T, U, AI, AJ; spec §49–55, §72, §89–93, §121, §148–150, §155.

- [x] Record the Phase 2 approval and the Phase 3 start in `docs/DECISIONS.md`
- [x] SQLite `BEGIN IMMEDIATE` support in the engine (short write transactions)
- [x] Job state machine (spec §89): states, allowed-transition table, invalid transition raises
- [x] Retry engine (spec §92–93): TRANSIENT / PERMANENT, exponential backoff with full jitter, DEAD_LETTER
- [x] Migration 0002: `jobs`, `workers`, `gpu_locks`, `system_state` (kill switch)
- [x] Job queue: idempotent enqueue, atomic lease, heartbeat, lease-token fencing, complete / fail / cancel
- [x] Kill switch (spec §148): stored in the DB, checked on every lease
- [x] Process identity (spec §52): PID + create time, tolerance 1 s
- [x] Atomic file writes (spec §72): `.tmp` → fsync → validate → sha256 → `os.replace` with retries
- [x] Windows Job Object with kill-on-close (spec §55), one per worker process so a dead worker's children die too; POSIX fallback for CI
- [x] GPU lock (spec §51, report T): Named Mutex `Local\AIContentFactory.GPU0` + DB registry + heartbeat + STALE / RECOVERING
- [x] Worker runner: lease → run → heartbeat → result; GPU worker runs one job and exits (spec §49)
- [x] Supervisor: spawn workers (BELOW_NORMAL, affinity ≤ 10 cores, `PYTHONUTF8=1`), restart, safe shutdown (spec §149)
- [x] Crash recovery at startup (spec §150): leases, workers, GPU locks, `.tmp` files
- [x] CLI: `factory worker`, `factory supervise`, `factory queue`, `factory kill-switch`, `factory recover`
- [x] Fault tests: kill a worker mid-job, kill the GPU lock owner, kill the supervisor (Job Object), 4-process lease race, lost-lease fencing, SQLITE_BUSY
- [x] Doctor: queue and GPU lock checks
- [x] CI green on Windows and Linux
- [ ] **Verify on the laptop:** `factory test`, `factory doctor`, `factory supervise` smoke run

## Not in Phase 3 (by design)
Artifacts table and hash validation arrive with ingestion (Phase 6). VRAM calibration is Phase 7. Scheduler and backpressure need pipelines (Phase 5+). Web UI is Phase 4.
