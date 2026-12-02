# Autonomous continuation state

The objective is a low-cost local ContentAccount workflow from script to reviewed video and approved publication. On 2 December 2026 the team verified speech from text in Russian and English, an immutable Character Bible profile, two local CUDA Mark takes, finished OpenEdit masters and X simulation bound to the exact approved media.

Resume in the registered `oss-local-voice/rig` worktree on branch `codex/oss-local-voice`. [Draft PR #79](https://github.com/nugamak/AIContentFactory/pull/79) targets `codex/second-avatar-rig` at `80622d0e22206b3f90ac04d3b9e91208989e418d` on #78. The speech implementation is `c91853d38e0e7f8cfdbb1f7c4a770b8d41178cc6`. Check `git status --short --branch`, compare `git rev-parse HEAD` with the PR head, and read the matching Actions run.

The owner confirmed publishing this branch in the private repository. GitHub accepted the initial head `4841dea26ea42fed475c0f4e4bb5f22f027e15a4`. Its local backup is `data/oss-adoption/runtime/oss-local-voice.bundle`. [Current hosted checks](https://github.com/nugamak/AIContentFactory/pull/79/checks) follow the PR head. Merge into main requires separate owner authorization.

Read [provenance](OSS_ADOPTED_CODE_PROVENANCE.md), [rights](OSS_LICENSE_AND_MODEL_RIGHTS.md) and [actual runs](OSS_REAL_INFERENCE_RESULTS.md) for source pins, licensing, Windows/Ubuntu tests and local artifacts. For reruns use the two original synthetic fixtures and the existing model/runtime manifests. The Windows browser harnesses and evidence live under `data/oss-adoption/uat` and `data/oss-adoption/uat-en`. Use a fresh isolated database for each unattended run.

1. **Neural voice.** The [Piper artifact review](OSS_LICENSE_AND_MODEL_RIGHTS.md#piper-voice-artifacts) records five exact candidates. Prefer the Denis CC0 training chain for the Russian comparison. Match the English model to the trainer's release and confirm voice-use rights for the intended character. If locally available, compare allowed pinned voices with the original eSpeak prompts. The search of Factory data, the user cache and Codex project directories found none of the named files.
2. **Local video.** Confirm the exact VACE model store against the 17-file manifest. If the store remains absent, evaluate a separately permitted, lightweight candidate by reading its exact artifact manifest. GPU inference for VACE is blocked in this session by unavailable pinned weights.
3. **Editing signal.** Advance the PySceneDetect candidate with a rights-cleared mixed gameplay/lifestyle corpus, compare with existing selection evidence, then determine whether a bounded optional observation improves acceptance.

Keep the 40 unidentified historical entries and the incomplete audit open. Resume against [backlog](AUTONOMOUS_OSS_BACKLOG.md) and [inventory](OSS_COMPLETE_INVENTORY.csv). Production OAuth, real publication, paid API and merge each require the corresponding owner action.
