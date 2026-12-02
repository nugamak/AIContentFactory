# Autonomous continuation state

The objective is a low-cost local ContentAccount workflow from script to reviewed video and approved publication. On 2 December 2026 the team verified speech from text in Russian and English, an immutable Character Bible profile, two local CUDA Mark takes, finished OpenEdit masters and X simulation bound to the exact approved media.

Work in the independent clone under the original Factory workspace at `data/oss-adoption/product`. Branch `codex/oss-local-voice` starts from `80622d0e22206b3f90ac04d3b9e91208989e418d` on Draft PR #78. Feature commit `c91853d38e0e7f8cfdbb1f7c4a770b8d41178cc6`. Run `git status --short --branch` and `git log -3 --oneline` in that clone before continuing. Check hosted status on its exact published head before release decisions.

Automatic approval review rejected the first GitHub push as sensitive egress to a private repository. It requires direct confirmation for `codex/oss-local-voice` to `nugamak/AIContentFactory`. The Draft PR and its hosted CI are pending that confirmation. A verified full-history bundle is stored at `data/oss-adoption/runtime/oss-local-voice.bundle`.

Read [provenance](OSS_ADOPTED_CODE_PROVENANCE.md), [rights](OSS_LICENSE_AND_MODEL_RIGHTS.md) and [actual runs](OSS_REAL_INFERENCE_RESULTS.md) for source pins, licensing, Windows/Ubuntu tests and local artifacts. For reruns use the two original synthetic fixtures and the existing model/runtime manifests. The Windows browser harnesses and evidence live under `data/oss-adoption/uat` and `data/oss-adoption/uat-en`. Use a fresh isolated database for each unattended run.

1. **Neural voice.** Verify named voice and data rights against a specific Vosk or Chatterbox artifact. Pin local dependency/runtime files and compare pronunciation and measured resources against the existing RU/EN WAVs. Externally gated for unapproved large downloads and voices with unclear commercial rights.
2. **Local video.** Confirm the exact VACE model store against the 17-file manifest. If the store remains absent, evaluate a separately permitted, lightweight candidate by reading its exact artifact manifest. GPU inference for VACE is blocked in this session by unavailable pinned weights.
3. **Editing signal.** Advance the PySceneDetect candidate with a rights-cleared mixed gameplay/lifestyle corpus, compare with existing selection evidence, then determine whether a bounded optional observation improves acceptance.

Keep the 40 unidentified historical entries and the incomplete audit open. Resume against [backlog](AUTONOMOUS_OSS_BACKLOG.md) and [inventory](OSS_COMPLETE_INVENTORY.csv). Production OAuth, real publication, paid API and merge each require the corresponding owner action.
