# AI Content Factory

Local-first, Windows-first engine for discovering, producing and publishing short-form video, starting with the Shorts Autopilot module.

Status: Phase 5 (Discovery Foundation) is closed and merged. Phase 6 is not started. See [`docs/TASKS.md`](docs/TASKS.md).

## First run on the laptop

Needs [uv](https://docs.astral.sh/uv/) (already installed) and Git. No administrator rights.

```powershell
cd C:\Users\agai2
git clone https://github.com/nugamak/AIContentFactory.git
cd AIContentFactory
.\factory.cmd init --ffmpeg-from "C:\Users\agai2\Desktop\ffmpeg-9.0.2-essentials_build\ffmpeg-9.0.2-essentials_build\bin"
.\factory.cmd doctor
.\factory.cmd test
```

`init` creates `data\`, copies FFmpeg into `tools\ffmpeg\bin`, applies database migrations and loads the Gaming and Food accounts. It is safe to run again.

## Commands

| Command | What it does |
|---|---|
| `factory doctor [--quick] [--json]` | Checks Python, FFmpeg features, NVENC, GPU, database, disk, ports |
| `factory compare-encodes REFERENCE CANDIDATE --model FILE` | Compare aligned BT.709 SDR encodes locally and print mean VMAF and the lowest-scoring video frame as JSON |
| `factory init [--ffmpeg-from DIR]` | Data folders, FFmpeg copy, migrations, seed |
| `factory db upgrade` / `status` / `seed` | Migrations (with a backup first) and loading `configs\` |
| `factory config show gaming [--freeze]` | Effective config for an account; `--freeze` stores an immutable snapshot |
| `factory serve` | Control Center and API on `http://127.0.0.1:8000` (API docs at `/api/docs`) |
| `factory ui build` | Install locked npm packages and build the web UI |
| `factory ai set-key` / `clear-key` / `status` | A provider instance's API key (`--provider`, default `anymodel`) in Windows Credential Manager (hidden prompt, never shown again); gateway and role routing |
| `factory supervise` | Start the workers; Ctrl+C stops them safely (finish, wait, terminate, reclaim) |
| `factory queue status` | Jobs by state, running workers, GPU lock, kill switch |
| `factory queue diag noop\|sleep\|fail\|spawn_child\|gpu_hold` | Queue a diagnostic job (self-test, fault drills) |
| `factory queue cancel JOB` / `retry JOB` | Cancel a job / queue a FAILED or DEAD_LETTER job again |
| `factory kill-switch on\|off\|status [--cancel-active]` | STOP ALL: no new jobs start; `--cancel-active` also stops running ones |
| `factory recover` | Crash recovery now: dead workers, expired leases, GPU lock, `*.tmp` files |
| `factory asr prepare-model ROLE --from-dir DIR` / `--download` | Verify and install a pinned ASR model (`configs\asr.toml`) into `data\models\asr`; workers never download |
| `factory asr probe` | Run the GPU readiness probe once, as the supervisor does, and print its record (nothing is stored) |
| `factory test [pytest args]` | Test suite |

On Windows run them as `.\factory.cmd <command>`.

For `compare-encodes`, configure FFmpeg with the `libvmaf` filter and FFprobe, and supply the pinned [Netflix v0.6.1 model](https://github.com/Netflix/vmaf/blob/69c81c9f5d21a2dbc272d80bb0ddbe3dc6b94a06/model/vmaf_v0.6.1.json). Factory verifies its SHA-256 before measuring. Use a candidate encoded from the same reference footage. The command checks the first video stream, geometry, display matrix, color tags, frame times and duration. It supports tagged BT.709 8-bit yuv420p. Output includes both file digests, the library version and the zero-based frame number and presentation time of the lowest score. It measures video only and runs independently of master approval.

The ASR runtime is optional and not installed by a plain `uv sync`: `uv sync --extra asr` for the CPU, or
`uv sync --extra asr --extra asr-gpu` on Windows for the GPU (cuBLAS 12 from a pinned wheel; no CUDA Toolkit, no
cuDNN). Each model is then prepared once: `factory asr prepare-model small --download` (or `--from-dir DIR`).

## Control Center (web UI)

Needs Node.js (the laptop has Node 24). Build the UI once, then start the server:

```powershell
.\factory.cmd ui build
.\factory.cmd serve
```

Open http://127.0.0.1:8000. Start `.\factory.cmd supervise` in a second window so workers run and the dashboard shows
live work. The interface is in Russian by default; switch to English under Settings → Interface (this does not
change any account's content language). For UI development: `cd frontend; npm run dev` (http://127.0.0.1:5173, proxies `/api` to the server).

## Phase 3 check on the laptop

```powershell
git pull
.\factory.cmd db upgrade
.\factory.cmd test
.\factory.cmd doctor
.\factory.cmd queue diag sleep --seconds 20
.\factory.cmd queue diag gpu_hold --seconds 10 --vram-mb 1500
.\factory.cmd supervise
```

In a second window: `.\factory.cmd queue status` shows the jobs and the workers with
their PIDs. End the CPU worker that runs the sleep job in Task Manager (Details tab,
by PID): the job is retried by a new worker and completes. Then press Ctrl+C in the first window: the supervisor stops and no
`python.exe` from the factory is left in Task Manager.

## Layout

```
factory/            Python package (spec §157 layout lives inside it)
  backend/          settings, config models + resolver, database, services, API, doctor
    jobs/           job states, retry engine, queue with leases, kill switch
    workers/        worker runner, supervisor, Job Objects, GPU lock, crash recovery
frontend/           web Control Center: Vite + React + TypeScript (src/styles holds the design tokens)
configs/            global.toml and accounts/*.toml: the seed and editable defaults
docs/               specification, Phase 1 report, decisions, tasks, audit
tests/
data/               runtime data, git-ignored: db, temp, output, logs, backups
tools/ffmpeg/       FFmpeg copy, git-ignored
```

## Documents

- Rules for Claude Code: [`CLAUDE.md`](CLAUDE.md)
- Specification: [`docs/MASTER_PROMPT.md`](docs/MASTER_PROMPT.md)
- Architecture report: [`docs/PHASE1_REPORT.md`](docs/PHASE1_REPORT.md)
- Decisions: [`docs/DECISIONS.md`](docs/DECISIONS.md)
