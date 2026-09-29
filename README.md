# AI Content Factory

Local-first, Windows-first engine for discovering, producing and publishing short-form video, starting with the Shorts Autopilot module.

Status: Phase 2 (core backend, config, database) in review. See [`docs/TASKS.md`](docs/TASKS.md).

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
| `factory init [--ffmpeg-from DIR]` | Data folders, FFmpeg copy, migrations, seed |
| `factory db upgrade` / `status` / `seed` | Migrations (with a backup first) and loading `configs\` |
| `factory config show gaming [--freeze]` | Effective config for an account; `--freeze` stores an immutable snapshot |
| `factory serve` | API on `http://127.0.0.1:8000` (docs at `/api/docs`) |
| `factory test [pytest args]` | Test suite |

On Windows run them as `.\factory.cmd <command>`.

## Layout

```
factory/            Python package (spec §157 layout lives inside it)
  backend/          settings, config models + resolver, database, services, API, doctor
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
