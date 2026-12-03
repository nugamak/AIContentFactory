# Implementation progress · 3 December 2026

| Work | State | Evidence |
|---|---|---|
| Restore historical inventory | 429 normalized inventory records, 282 distinct public GitHub repository IDs and 40 unresolved historical rows | 407 historical IDs reconciled with 256 Council raw labels, 228 Council capability cards and 44 initial GitHub metadata responses. The [full metadata refresh](UPSTREAM_IDENTITY_CHECK.md) verified all canonical GitHub IDs and default-branch revisions. |
| Implement local RU/EN speech | INTEGRATED in feature branch | Commit `c91853d38e0e7f8cfdbb1f7c4a770b8d41178cc6` includes the server adapter, Character Bible revision field, UI and tests. |
| Verification | Windows 21 passed, Ubuntu 21 passed, UI units 4 passed, TypeScript and production build passed | Two Edge runs finished the complete text-to-Mark-to-Review-to-X-simulation path. Ubuntu actual WAV inference ran through the same Factory adapter. |
| Release | [Draft PR #79](https://github.com/nugamak/AIContentFactory/pull/79) on #78 | [Hosted CI](https://github.com/nugamak/AIContentFactory/actions/runs/46950559340) passed on `e3522ecc`. Windows 2,780 passed and 10 skipped, Ubuntu 2,778 passed and 12 skipped, Playwright 189 passed. |
| Ten-account mock batch | RUNTIME_VERIFIED on Windows and Ubuntu | Each run produced ten account-owned H.264 masters, ten distinct mock receipts and one quota debit per account. |
| Piper CPU acceptance | RUNTIME_VERIFIED as an isolated experiment | Two named, pinned voices on Windows and Ubuntu. Five scripts per language scored against eSpeak on Windows. [Recognition outcomes](PIPER_ESPEAK_ASR_RESULTS.json) |
| Neural TTS preflight | TEST_FIRST | Vosk local loader and exact model archive metadata reviewed. Current larger Chatterbox files pinned as metadata. Voice/data rights and qualified local weights remain open. |
| Cinematic generation | INTEGRATED as an opt-in GGUF engineering pilot | The separate 12-file store passed verification. The local RTX 3060 generated 2.125-second shots, and Windows and Ubuntu exported narrated cuts with the generated footage. [Measurements](VACE_GGUF_RESULTS.json) |
| Motion qualification | RUNTIME_VERIFIED on one Windows GPU and two editing environments | A single 121-frame Wan shot filled a 15-second narrated edit. The authored CPU control preserved an 18° roll. Five pose guides elicited a visible neural tilt with transient artifacts. [Measurements](VACE_MOTION_RESULTS.json) |
| Independent editor proof | DEFER PySceneDetect integration | [Ten-fixture comparison](PYSCENEDETECT_COMPARISON.json) favors Factory FFmpeg with 10/12 known cuts and zero false positives. |
| Authored gesture transfer | INTEGRATED as an optional CPU tool | Three.js transfers two arms to different bone lengths. The resulting action reference passed export, decoded-frame checks, replay, withdrawal and isolation on both OSes. [Runs](POSE_MOTION_RESULTS.json) |
| Follow-up on the #80 product checkout | Isolated runtime qualification | Denis and Joe reached real avatar masters. OpenCV warped two owned gestures on Windows and Ubuntu. Two narrated reference cuts passed replay and withdrawal. VACE checks covered actual GGUF directories and selected numerical samples. [Scope and measurements](RUNTIME_QUALIFICATION.md) |
| Owned pose references | RUNTIME_VERIFIED on Windows and Ubuntu | [Three authored poses](OWNED_POSE_REFERENCE_RESULTS.json) reached a real 15-second cut with verified character, rights, repeat export and account isolation. |

The original checkout still has its original changes in docs/DECISIONS.md and docs/TASKS.md. Work ran in an independent clone under the original checkout's ignored data directory, based on the verified Tavi stack. No changes were made to platform billing, model weights or the live database.

The [level-matched listening tool](LOUDNESS_QUALIFICATION.md) reproduced its complete packet on Windows and Ubuntu. The [five-point portrait tool](PORTRAIT_CROP_QUALIFICATION.md) produced the same front-reference PNG on both systems and each exported a fifteen-second Creative Library cut. Source grants, account isolation and withdrawal were exercised on the resulting asset.
