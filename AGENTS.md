# AI Content Factory — agent guidance

## Current authority

The owner's [standing engineering delegation](docs/DECISIONS.md#2026-12-04--standing-engineering-delegation), dated 2026-12-04, authorizes Astra/Codex to continue OSS research, implementation, fixes, necessary isolated dependencies, validation, and branch/PR publication without repeated confirmation. The OSS chat submits improvements through PRs. The primary application chat alone integrates into `main` under the [integration decision](docs/DECISIONS.md#2026-12-04--integration-ownership). It supersedes older phase-stop and per-merge owner-approval instructions for this work. Follow newer direct user instructions.

## Continue the work

- Read the current [OSS state](docs/oss/AUTONOMOUS_STATE.md) and [backlog](docs/oss/AUTONOMOUS_OSS_BACKLOG.md). Check Git/worktree state and fresh remote heads before choosing the next useful unblocked task.
- Preserve concurrent work. Use an isolated branch/worktree where needed; never overwrite another worker's changes.
- Deliver small working capabilities with proportionate verification. Record the result and continue; do not stop solely because a phase, report or PR is complete.
- Prefer compatible existing modules and libraries. Distinguish documentation review, source inspection, component execution and an integrated user result.
- Verify current bases, exact commits, relevant tests and required reviews/checks before integration. Reconcile stacked branches in dependency order. A draft can become ready when its actual work is ready; another owner confirmation is not required.
- Record blockers precisely, continue independent tasks, and keep the state/backlog restartable. Claim background execution only when a configured runner actually exists.

## Existing engineering contracts

Use [CLAUDE.md](CLAUDE.md) and the relevant sections of [the specification](docs/MASTER_PROMPT.md) for technical constraints. Keep account isolation, immutable edits/masters, exact-artifact Review decisions, rights/provenance, GPU coordination and atomic publication intact. Existing financial limits, credential scopes, machine privileges and external publishing settings still apply.

Communicate with the owner in Russian. Keep code, identifiers, commit messages and project documentation in English, except quoted owner instructions and localized product text.
