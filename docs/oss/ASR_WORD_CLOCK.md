# Can ASR time an avatar gesture to a word?

For these five synthetic English lines, use the native SLT synthesis events when timing an edit or gesture to a word. The configured Factory CPU recognizer returned 55 of the 56 words correctly. On the original recordings, only 10 of those 55 had both boundaries within one frame at 24 fps. Adding 500 ms of digital silence before the same speech reduced that number to eight. Reviewers can use the recognized text and audition the boundaries before approving a cut.

## What ran

The reference was the five English lines from the [SLT speech trial](RHVOICE_SLT_TRIAL.md). RHVoice returned lexical offsets and start/end sample indices on the 24 kHz waveforms. The capture checks the SHA-256, frame count, sample rate and source text against those callbacks. Windows and Ubuntu previously produced identical WAVs and native events. The decoder resampled each recording to 16 kHz, then ran it both unpadded and with 8,000 leading zero samples. The same 500 ms was added to the reference for that comparison. These references describe synthesis events. There was one synthetic speaker and no human phonetic annotation.

Both decoder configurations ran offline on Windows, with the Factory-verified small model, int8 and four CPU threads. The control explicitly requested English word timestamps with one temperature, five beams, no prompt, no VAD and no previous-text conditioning. The Factory trial ran its configured CPU main pass with VAD and its normal minimum-duration word repair. It measured returned segment words before the separate coverage recovery and publishing stages. Seeds, options, runtime versions, model hashes, per-word output and reference values are in the captures. Ubuntu reran the scorer and regression tests on the saved outputs. [Control capture](ASR_WORD_CLOCK_CAPTURE.json) · [Factory capture](ASR_WORD_CLOCK_FACTORY.json)

| Decoder and leading silence | Word edits / 56 | Both edges within 1 frame / 55 exact matches | Start absolute error, median / P95 | End absolute error, median / P95 |
|---|---:|---:|---:|---:|
| Control, original | 1 | 10 | 40 / 140 ms | 70 / 160 ms |
| Factory, original | 1 | 10 | 40 / 140 ms | 70 / 160 ms |
| Control, 500 ms | 1 | 9 | 70 / 500 ms | 70 / 160 ms |
| Factory, 500 ms | 1 | 8 | 60 / 320 ms | 60 / 160 ms |

Each condition substituted “editor” for “avatar”. Word edit distance counts insertions, substitutions and deletions after case-folding and punctuation removal. Only exactly matched words contribute timing errors. P95 uses nearest rank. At 24 fps the acceptance window is 41.67 ms per edge. A match requires both edges to fall within that window. The two padding conditions reuse the same speech.

## Component reviewed

The installed faster-whisper 1.2.1 transcription module matched release Git blob `51eb1c505bf1aa5d3a9fb5b7d2cd9811845b6558`. Its alignment method maps CTranslate2 token alignment jumps onto word boundaries. The timestamp writer merges punctuation, limits some unusually long durations and rounds to hundredths of a second. At the pinned upstream head, the ASTs of the timestamp writer and punctuation merger match the release. The alignment method gained a guard for empty results from very short windows. Only the installed release executed in this experiment. [Installed release source](https://github.com/SYSTRAN/faster-whisper/blob/65882eee9f5cdbeeb2d877f1131d48cf241b327d/faster_whisper/transcribe.py#L1567-L1766) · [Compared head](https://github.com/SYSTRAN/faster-whisper/blob/6cb639e70786aea42b9233006ae60eaf07190bdb/faster_whisper/transcribe.py#L1734-L1808) · [MIT notice](https://github.com/SYSTRAN/faster-whisper/blob/65882eee9f5cdbeeb2d877f1131d48cf241b327d/LICENSE)

## Reproduce

Use the five English WAVs and adjacent native receipt from the SLT trial. Supply the Factory ASR model-store directory and a fresh output filename for each capture. Both use the installed ASR extra. Scoring the retained captures uses the Python standard library.

```text
python tools/oss-probes/compare_asr_word_clock.py capture SLT/receipt.json MODEL_STORE control.json
python tools/oss-probes/compare_asr_word_clock.py capture --factory SLT/receipt.json MODEL_STORE factory.json
python tools/oss-probes/compare_asr_word_clock.py score docs/oss/ASR_WORD_CLOCK_FACTORY.json
python -m pytest -q tests/test_asr_word_clock_probe.py tests/test_rhvoice_slt_trial.py tests/test_slt_excerpt.py
```
