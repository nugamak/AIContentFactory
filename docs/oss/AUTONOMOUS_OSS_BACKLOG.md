# Autonomous OSS backlog

All observed candidates and historical mentions are indexed in the [inventory](OSS_COMPLETE_INVENTORY.csv). The [capability matrix](OSS_CAPABILITY_EXTRACTION_MATRIX.md) relates the candidates to Factory areas. Exclude unresolved rows from counts of confirmed repositories.

| Priority | Candidate or work | Benefit | Resource or rights gate | Acceptance | Current result |
|---|---|---|---|---|---|
| P0 | eSpeak NG, versioned Voice Profile, Mark and OpenEdit | Local script-to-reviewed-master pilot with no billable inference | Separate tested eSpeak/Mark/OpenEdit runtime and rights confirmation | RU/EN WAV, exact 15 s MP4, review replay, mock publication and isolated accounts | INTEGRATED in feature branch |
| P1 | Vosk TTS RU, Chatterbox bilingual, Piper/RHVoice alternatives | Natural speech with a stable voice | Exact allowed data/weights and no automatic model download. Budget CPU RAM and compare stronger GPU tier. | Pin artifacts and data terms. Run identical RU/EN prompts, validate PCM and do listening/ASR comparison against eSpeak. | TEST_FIRST |
| P1 | H3 versus Wan2.2, VACE, SkyReels, ComfyUI | Local cinematic scenes | H3 weights are LICENSE_BLOCKED. Other candidates need a cleared, available checkpoint and resource budget. | Capture I2V/ref clip and measurements in existing VACE production boundary. | TEST_FIRST for cleared alternatives |
| P1 | LiveTalking, MuseTalk, LivePortrait | Photoreal avatar provider | Face detector, checkpoint, datasets and source likeness rights | Offline 5/15 s MP4, persistence, eye/lip motion and identity acceptance. | TEST_FIRST for LiveTalking, LICENSE_BLOCKED for reviewed default paths |
| P2 | Owned pose library, Blender integration, gallery concepts | Consistent views, poses and wardrobe | Original artwork or explicit commercial asset rights | Reproduce an owned pose and verify account-scoped provenance. | ADAPT_READY for own inputs |
| P2 | OpenEdit, PySceneDetect, HyperFrames, OpenFilm, Remotion, OpenShorts | Multi-scene editing quality and transcript editing | Review source/license and deterministic export contract | Benchmark one local scene cue and preserve current approval hashes. | INTEGRATED for OpenEdit, TEST_FIRST for PySceneDetect |
| P2 | Mixpost / Postiz and existing Social Hub | Reliable campaigns, retry and analytics | Mock-only until explicit production OAuth/publication approval | Run a ten-account schedule and verify idempotency, quotas, rights and receipts. | ADAPT_READY for Mixpost patterns, INSPIRE_ONLY for Postiz |
| P3 | EGM, Modern Web Guidance, Elephant Goldfish, Impeccable, Superpowers, Playwright | Defensive reviews and interface accessibility | Match exact license and use local generated-code evidence | Validate keyboard flow, screen-reader status and a published-head hosted run. | Existing Playwright extended |
| P3 | 40 unidentified historical records | Recover missing upstream identities | Original registry, matrix or owner-provided canonical link | Resolve separately with source evidence. | DEFER |

The next independent tasks are the neural TTS artifact review, the VACE package/right preflight, and PySceneDetect source-to-Fixture evaluation. Restricted providers stay outside runnable configurations until their prerequisites are satisfied.
