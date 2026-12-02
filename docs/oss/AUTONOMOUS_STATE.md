# Autonomous continuation state

The objective is a low-cost local ContentAccount workflow from script to reviewed video and approved publication. On 2 December 2026 the team verified speech from text in Russian and English, an immutable Character Bible profile, two local CUDA Mark takes, finished OpenEdit masters and X simulation bound to the exact approved media.

Resume in the registered `oss-local-voice/rig` worktree on branch `codex/oss-local-voice`. [Draft PR #79](https://github.com/nugamak/AIContentFactory/pull/79) targets `codex/second-avatar-rig` at `80622d0e22206b3f90ac04d3b9e91208989e418d` on #78. The speech implementation is `c91853d38e0e7f8cfdbb1f7c4a770b8d41178cc6`. Check `git status --short --branch`, compare `git rev-parse HEAD` with the PR head, and read the matching Actions run.

The owner confirmed publishing this branch in the private repository. GitHub accepted the initial head `4841dea26ea42fed475c0f4e4bb5f22f027e15a4`. Its local backup is `data/oss-adoption/runtime/oss-local-voice.bundle`. [Current hosted checks](https://github.com/nugamak/AIContentFactory/pull/79/checks) follow the PR head. Merge into main requires separate owner authorization.

The acceptance changes are in `282156b6e51c1c7f07ac0fe52b033c0091ffab1a`. GitHub returned zero checks on the two earlier heads during its [Actions and Webhooks incident](https://stspg.io/1vhl5mtky7g3). Use the current PR head when checking the release gate.

Read [provenance](OSS_ADOPTED_CODE_PROVENANCE.md), [rights](OSS_LICENSE_AND_MODEL_RIGHTS.md) and [actual runs](OSS_REAL_INFERENCE_RESULTS.md) for source pins, licensing, Windows/Ubuntu tests and local artifacts. For reruns use the two original synthetic fixtures and the existing model/runtime manifests. The Windows browser harnesses and evidence live under `data/oss-adoption/uat` and `data/oss-adoption/uat-en`. Use a fresh isolated database for each unattended run.

The ten-account Social Hub acceptance passed on Windows in 591.50 seconds and on Ubuntu in 724.60 seconds for the portfolio case. Reproduce with `python -m pytest -q tests/acceptance_social_portfolio.py --junitxml=portfolio.xml` and an explicit `FACTORY_FFMPEG_DIR` with FFmpeg and ffprobe. Use `FACTORY_REQUIRE_FFMPEG=1`. The test uses disposable storage. The Ubuntu JUnit in the working tree's `data/pr79-acceptance` records all ten receipt and manifest pairs. The separate real eSpeak smoke test passed both profiles on Windows and Ubuntu. Ubuntu CI provisions the distro runtime for this check.

1. **Neural voice.** The [Piper artifact review](OSS_LICENSE_AND_MODEL_RIGHTS.md#piper-voice-artifacts) pins six candidates. The owner approved the two-model isolated comparison. Reuse the verified files in this worktree's `data/pr79-acceptance/piper` and the [voice benchmarks](OSS_REAL_INFERENCE_RESULTS.md). The next product decision requires a listening evaluation on the intended cast and an explicit runtime/voice provisioning boundary.
2. **Local video.** Confirm the exact VACE model store against the 17-file manifest. If the store remains absent, evaluate a separately permitted, lightweight candidate by reading its exact artifact manifest. GPU inference for VACE is blocked in this session by unavailable pinned weights.
3. **Editing signal.** Advance the PySceneDetect candidate with a rights-cleared mixed gameplay/lifestyle corpus, compare with existing selection evidence, then determine whether a bounded optional observation improves acceptance.

Keep the 40 unidentified historical entries and the incomplete audit open. Resume against [backlog](AUTONOMOUS_OSS_BACKLOG.md) and [inventory](OSS_COMPLETE_INVENTORY.csv). Production OAuth, real publication, paid API and merge each require the corresponding owner action.
