# Implementation progress · 2 December 2026

| Work | State | Evidence |
|---|---|---|
| Restore historical inventory | 426 normalized inventory records, 279 GitHub repository keys and 40 unresolved historical rows | 407 historical IDs reconciled with 256 Council raw labels, 228 Council capability cards and 44 current GitHub metadata responses. Historical and current evidence remain in separate fields. |
| Implement local RU/EN speech | INTEGRATED in feature branch | Commit `c91853d38e0e7f8cfdbb1f7c4a770b8d41178cc6` includes the server adapter, Character Bible revision field, UI and tests. |
| Verification | Windows 21 passed, Ubuntu 21 passed, UI units 4 passed, TypeScript and production build passed | Two Edge runs finished the complete text-to-Mark-to-Review-to-X-simulation path. Ubuntu actual WAV inference ran through the same Factory adapter. |
| Release | [Draft PR #79](https://github.com/nugamak/AIContentFactory/pull/79) on #78 | First push confirmed on the private repository. [Hosted head checks](https://github.com/nugamak/AIContentFactory/pull/79/checks) govern CI acceptance. |
| Ten-account mock batch | RUNTIME_VERIFIED on Windows and Ubuntu | Each run produced ten account-owned H.264 masters, ten distinct mock receipts and one quota debit per account. |
| Piper CPU acceptance | RUNTIME_VERIFIED as an isolated experiment | Two named, pinned voices on Windows and Ubuntu. Five scripts per language scored against eSpeak on Windows. [Recognition outcomes](PIPER_ESPEAK_ASR_RESULTS.json) |
| Neural TTS preflight | TEST_FIRST | Vosk local loader and exact model archive metadata reviewed. Current larger Chatterbox files pinned as metadata. Voice/data rights and qualified local weights remain open. |
| Cinematic preflight | LOCAL_TASK_BLOCKED on the presently pinned VACE store | Existing 19.04 GB manifest and offline worker reviewed. Known model roots did not contain the exact artifact. |
| Independent editor proof | TEST_FIRST | PySceneDetect executed against four original synthetic fixtures. Hard cuts matched ground truth. Wraparound motion generated false cuts. |

The original checkout still has its original changes in docs/DECISIONS.md and docs/TASKS.md. Work ran in an independent clone under the original checkout's ignored data directory, based on the verified Tavi stack. No changes were made to platform billing, model weights or the live database.
