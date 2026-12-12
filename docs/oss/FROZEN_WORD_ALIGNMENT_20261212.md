# Frozen transcript word timing

**Decision: DEFER.** Retain Factory's saved Faster Whisper boundaries and the existing Review safeguards. On 142 words with a reference clock, 94 had both edges within 100 ms using the current decoder, compared with 81 using Faster Whisper directly on verified text and 76 using stable-ts. Both forced aligners also assigned 320–660 ms to an inserted word that was never spoken. A proposed alignment needs independent confirmation before it can move a cut or overwrite a reviewed artifact. [Numeric receipt](FROZEN_WORD_ALIGNMENT_RESULTS.json)

## Components and origins

- **SOURCE_REVIEWED and RUNTIME_TESTED:** `jianfch/stable-ts` 2.19.1, PyPI SHA-256 `0ecaf1ed93e029839569618d2da9a57b883ad04db21f0680146e0650caaf4f52`. The shipped adapter `stable_whisper/alignment.py` and core `stable_whisper/non_whisper/alignment.py` match commit `d89c6250fd4745115b44b83a8a3f7ebfd0e2a1f1`, blobs `d804a2849c9684cc4e493e252af2c173cdb7e0c4` and `47f0d58bdc1f07f203d723f722308a75d8efbb26`. The adapter accepts the already loaded Faster Whisper model. The core batches text tokens, derives timings from acoustic alignment and adjusts spans around predicted silence. MIT permits commercial use with the required notice. The registry snapshot also records the newer public head, whose adapter file differs from the executed release. [Release](https://pypi.org/project/stable-ts/2.19.1/) · [Adapter](https://github.com/jianfch/stable-ts/blob/d89c6250fd4745115b44b83a8a3f7ebfd0e2a1f1/stable_whisper/alignment.py#L166-L214) · [Core](https://github.com/jianfch/stable-ts/blob/d89c6250fd4745115b44b83a8a3f7ebfd0e2a1f1/stable_whisper/non_whisper/alignment.py#L245) · [License](https://github.com/jianfch/stable-ts/blob/d89c6250fd4745115b44b83a8a3f7ebfd0e2a1f1/LICENSE)
- **SOURCE_REVIEWED and RUNTIME_TESTED:** faster-whisper 1.2.1, commit `65882eee9f5cdbeeb2d877f1131d48cf241b327d`. The direct probe tokenizes the fixed transcript and invokes `WhisperModel.add_word_timestamps` against the loaded encoder. Factory's baseline invokes its normal CPU main pass and sanitizes returned segments before the separate coverage recovery stage. Both mechanisms use the existing MIT CTranslate2 Small package at `536b0662742c02347bc0e980a01041f333bce120`. The receipt pins the model digest. [Release implementation](https://github.com/SYSTRAN/faster-whisper/blob/65882eee9f5cdbeeb2d877f1131d48cf241b327d/faster_whisper/transcribe.py#L1567-L1766) · [License](https://github.com/SYSTRAN/faster-whisper/blob/65882eee9f5cdbeeb2d877f1131d48cf241b327d/LICENSE) · [Model card](https://huggingface.co/Systran/faster-whisper-small/blob/536b0662742c02347bc0e980a01041f333bce120/README.md)
- **Factory integration:** the baseline remains the existing feature. The new code is an isolated probe calling upstream packages. No code was copied from stable-ts and no dependency was added to the application. This trial changes neither saved transcripts nor Review masters.

## Comparable inputs and outcome

The 14 cases cover 59.70 seconds of audio. Each method used the same 16 kHz waveform and locally verified int8 weights in the same Windows Python 3.11 process, with four CTranslate2 CPU threads. The stable-ts path used CPU PyTorch and TorchAudio 2.9.1 with two Torch threads. GPU, model downloads, paid API calls and cold-start timing were outside this run. Factory decodes unknown speech. The two alignment paths already know the reference text, so preserving that text is a property of the input and shortcut, not an ASR accuracy gain.

| Reference group | Reference words | Factory ≤1 frame / 100 ms | Faster Whisper direct ≤1 frame / 100 ms | stable-ts ≤1 frame / 100 ms |
|---|---:|---:|---:|---:|
| Five original SLT lines | 56 | 10 / 41 | 8 / 31 | 5 / 30 |
| Same SLT lines with 500 ms leading silence | 56 | 8 / 33 | 8 / 32 | 4 / 28 |
| Three natural AMI meeting passages | 30 | 4 / 20 | 6 / 18 | 6 / 18 |
| Russian LibriVox narration | 19 | Text only, 17 matched | Text only, 19 preserved | Text only, 19 preserved |

Both word edges must meet the criterion, at 24 fps for the frame threshold. A textual edit never counts as a timing hit. The SLT clock uses native RHVoice synthesis events, with the same speech repeated under leading silence. AMI uses human orthographic transcripts with automatically aligned word timestamps. The probe takes one ten-word passage from each of `ES2004a`, `IS1009a` and `TS3003a` without concurrent word annotations. These are comparison references with their own timing error. The Russian excerpt is Chekhov's *Радость* read by Виталий, with published text and no independent word clock. [SLT evidence and license chain](ASR_WORD_CLOCK.md) · [AMI recordings and annotations, CC BY 4.0](https://groups.inf.ed.ac.uk/ami/download/) · [AMI timing method](https://groups.inf.ed.ac.uk/ami/corpus/transcription.shtml) · [LibriVox public-domain recording](https://librivox.org/multilingual-short-works-collection-037-poetry-prose-by-various/) · [Published Russian text](https://ru.wikisource.org/wiki/Радость_(Чехов))

On AMI, each forced path preserved all 30 words and produced six frame-level hits, versus 25 matches and four hits from the Factory decode. The same paths produced fewer 100 ms hits and roughly twice Factory's P95 boundary errors, so the frame count does not establish a general timing improvement. On the repeated synthetic controls, stable-ts returned three zero-length spans. Across all cases with the model already loaded, total measured times were 66.175 s for transcription, 5.507 s for direct fixed-text alignment and 5.809 s for stable-ts. The direct path was slightly faster and introduces no Torch dependency. All three are local processing stages with different input contracts.

For the negative control the probe inserted `xylophone` into the first exact SLT line without modifying its audio. Both aligners returned the same positive-duration span. This rules out using forced alignment alone to replace timings automatically, even with duration and range checks. If Review acquires a human-verified caption correction workflow, first evaluate the existing Faster Whisper path against manually inspected Russian speech and measure how often it can safely abstain. A separate GPU run and overlapping-speech accuracy remain open.

## Reproduce locally

Use the existing ASR extra, the prepared Small model, the five Windows WAVs from the SLT receipt, the three AMI mixed headset WAVs plus `ami_public_manual_1.6.2.zip`, and the local Russian PCM source used in the [Purffle trial](PURFFLE_SHORTS_20261211.md). Install stable-ts 2.19.1, openai-whisper 20250625 and CPU Torch/TorchAudio 2.9.1 in an isolated environment. The probe uses locally supplied assets only. GPU execution was not measured.

```text
python tools/oss-probes/prepare_frozen_word_alignment.py --native-capture docs/oss/ASR_WORD_CLOCK_FACTORY.json --slt SLT_WAV_DIR --ami AMI_DIR --russian LIBRIVOX_PCM_WAV --ffmpeg FFMPEG --output-dir FIXTURES
python tools/oss-probes/frozen_word_alignment.py --fixtures FIXTURES/fixtures.json --model-store LOCAL_ASR_MODELS --output LOCAL_RESULT.json
```

Keep the raw result and fixture files local. The committed receipt includes reference and waveform digests, exact model versions, numerical timing distributions, per-case counts and the absent-word control.
