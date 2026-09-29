# Phase 2 — Core backend, config, database

Goal (report section AL): `factory doctor` passes, migrations create the schema, Gaming and Food are seeded, and the config resolver produces immutable snapshots.

- [x] Record AN decisions in `docs/DECISIONS.md`
- [x] Python project: `pyproject.toml`, `uv.lock`, Python 3.11, approved dependencies only (+ `tzdata`)
- [x] Settings: project paths, FFmpeg path, data directories (no admin rights, no PATH changes)
- [x] Config models: account, discovery, publishing, rights, branding, subtitles, AI roles, budgets, experiments, lists
- [x] Resolver: GLOBAL → ACCOUNT → CATEGORY → CAMPAIGN → OVERRIDE, canonical JSON, sha256 snapshot
- [x] Rights policy: UNKNOWN can never auto-publish (validator + test)
- [x] Temporary topic overrides (this run / 24 h / 7 days / until disabled) fall back to AUTO_DISCOVERY
- [x] Database: SQLAlchemy models, SQLite WAL / busy_timeout / synchronous / foreign_keys, UTC-only timestamps
- [x] Alembic: initial migration, batch mode for SQLite, backup before upgrade
- [x] Seed: Gaming and Food accounts in AUTO_DISCOVERY, no specific topic (idempotent)
- [x] `factory doctor`: Python, FFmpeg features and runtime tests, NVENC, GPU/VRAM, database, disk, ports
- [x] API skeleton on 127.0.0.1: `/api/health`, `/api/accounts`, `/api/accounts/{slug}/effective-config`
- [x] Secret redaction in structured logs
- [x] Tests: 36 unit + integration tests
- [x] CI: GitHub Actions on Windows and Linux
- [ ] **Verify on the laptop:** `factory init --ffmpeg-from ...`, `factory doctor`, `factory test`

## Not in Phase 2 (by design)
Queue, leases, workers, GPU mutex and Job Objects are Phase 3. Web UI is Phase 4.
