# Real inference and media results · 2 December 2026

The 3 December [word-timing trial](ASR_WORD_CLOCK.md) used the real local CPU recognizer on five English lines in four conditions. In all four the recognizer matched 55 of 56 words. With 500 ms of leading silence, the configured Factory main pass put both ends within one 24 fps frame for eight of the 55 matches. The per-word captures are retained for independent scoring.

## Wan VACE on a 6 GiB laptop, 3 December

Windows generated silent 2.125-second square shots of the original Beacon robot, offline, using 20 denoising steps. The first shot preserved its face and antenna but barely turned the head. A two-endpoint camera guide enlarged the subject and produced a visible flash in the background. Two fresh Windows processes reproduced that take byte for byte. Guiding each frame with the same seed and prompt reduced the largest adjacent-frame mean RGB difference in the top-left 32×32 patch from 118.56 to 3.31 (8-bit range). The eye separation rose from 75.08 to 94.01 pixels over 17 frames. The account-scoped exporter on Windows and Ubuntu each assembled and replayed a 15-second narrated cut with two seconds of generated video. [All takes, measurements and export hashes](VACE_GGUF_RESULTS.json) · [Reproduction](../LOCAL_VACE_PILOT.md)

## Local speech

Both platforms produced 22,050 Hz mono PCM 16-bit. The same fixture and profile produced byte-identical WAVs on repeat and across the tested Windows and Ubuntu packages.

| Profile | Output duration | Bytes | Windows wall | Ubuntu wall | SHA-256 |
|---|---:|---:|---:|---:|---|
| espeak-ru/1 | 4.881 s | 215,310 | 0.418 s | 0.269 s | `3aad8ccf7bf7220a3a48d61f5afde8f00a7bd5c12020f6e25154936b7e923157` |
| espeak-en-us/1 | 4.862 s | 214,480 | 0.361 s | 0.035 s | `b268cf9be008aaf477e904d31700135831399fa88c73388928d0d5d5eb2048c9` |

These are elapsed samples including process startup and local output I/O. Ubuntu timings came from consecutive invocations. The sample size does not establish a platform speed ranking.

## Text through Mark, OpenEdit and Review

Each Windows/Edge scenario saved a Tavi Character Bible revision, synthesized speech in Avatar Studio, checked the exact WAV digest attached to the job and generated a 15-second MP4. CUDA executed the heavy Mark operators. OpenEdit rendered a 1080×1920 H.264/AAC master at 30 fps. The browser played the master and approved the exact version. Local X simulation bound the same master, edit, decision, artifact and rights version. Duplicate job and publication requests returned existing IDs. Requests from another ContentAccount received 404 for the source take. The browser recorded zero off-origin requests.

| Speech profile | Mark inference | Avatar worker wall | Approved master SHA-256 | Mock receipt |
|---|---:|---:|---|---|
| Russian | 8.235 s | 17.047 s | `1632e775f6932efd315d3e52765563ea4479158e9340fb03b091b4e1fb2533c6` | `mock:X:309099860732018668` |
| US English | 8.453 s | 16.609 s | `81708212f1c5489c8ea67191331786ad853db053f9a1da4676fc574249c25da4` | `mock:X:224797362781573811` |

FFprobe verified the Russian source and both masters as 15.000 seconds, 450 frames, H.264/AAC. Source video is 540×960 and the masters are 1080×1920. Russian decoded WAV comparison at 16 kHz measured 0 ms shift and 0.99968 correlation in the master. English and Russian both have the characteristic formant sound of eSpeak. The Tavi result is stylized. Phoneme accuracy, independent naturalness scoring and photorealism are open.

Evidence relative to the original Factory workspace is under `data/oss-adoption/uat/evidence` and `data/oss-adoption/uat-en/evidence`. Each contains the WAV, source MP4, approved master, and browser JSON. Test media remains local.

## Speech recognition spot check

On 3 December 2026 an independent offline CPU decode used the Factory-verified Systran/faster-whisper-small revision `536b0662742c02347bc0e980a01041f333bce120` on those same WAV and approved MP4 hashes. The decode used int8, four threads, beam size five, explicit language, temperature zero, no text prompt and no VAD. Word edit distance uses Unicode case-folded words with punctuation removed. Each language had a single authored sentence.

| Input | Russian, 10 reference words | English, 14 reference words |
|---|---:|---:|
| Generated WAV | 7 edits (70%) | 0 edits |
| Approved 15-second master | 2 edits (20%) | 0 edits |

The recognizer substituted «Примет» for «Привет» and «Таня» for «Тави» in the Russian master. Padding the decoded Russian source with digital silence to 15 seconds gave those same two substitutions. Cropping the decoded master to the original 78,102 samples at 16 kHz also gave those two. Recognition results and file hashes are in the worktree's local `data/pr79-acceptance/voice-asr-baseline.json`.

## Paired Piper and eSpeak comparison

Each engine read five original scripts in each language, including the original two takes. The same Windows CPU recognizer decoded each recording with its language set, after padding to 15 seconds. The table counts word insertions, deletions and substitutions divided by the total reference words in that language. [All prompts, transcripts, audio hashes and scores](PIPER_ESPEAK_ASR_RESULTS.json)

| Language | eSpeak baseline | Piper candidate |
|---|---:|---:|
| Russian, 43 words | 29 edits (67.4%) | Denis, 8 edits (18.6%) |
| US English, 56 words | 0 edits (0.0%) | Joe, 6 edits (10.7%) |

Denis improved recognition on this small Russian corpus. In English the recognizer transcribed all five eSpeak recordings exactly, and confused the names Tavi and Nora in Joe's recordings. Human listening and speaker consistency across longer scripts remain open. The product keeps the existing versioned profiles while these external candidates undergo qualification.

Both platforms produced 22,050 Hz mono 16-bit PCM accepted by the existing Factory validator for 15-second takes. The first Denis/Joe outputs lasted 5.410/4.888 s on Windows and 5.433/4.818 s on Ubuntu. The same Windows seed reproduced each WAV across two fresh processes. Ubuntu's WAV digests and durations differed with the same model pins and seed. Preserve the actual WAV when replaying approved work. On Ubuntu model loading took 7.79–7.87 s and synthesis took 1.91–2.07 s, with peak process RSS 218–224 MiB. The retained trials use an isolated Piper installation. [Runtime and wheel evidence](OSS_ADOPTED_CODE_PROVENANCE.md#isolated-piper-trial)

## Independent editor proof

PySceneDetect ran on four original 320×180 synthetic fixtures at pinned revision facff3b7c4db4cd30ffcb7cd17a6d3262ebe2ec2, using the existing OpenCV 5.0.0 runtime in isolation. It found both known hard cuts at frames 60 and 120 and found no cut in continuous smooth bounce motion. It reported spurious cuts at frames 38, 76, 114 and 152 when a fast-moving object wrapped across the frame. The default 15-frame separation suppressed the second cut in a five-frame insert. A three-frame minimum recovered both insert cuts and retained the wraparound false positives.

Median runtime was 0.18–0.27 s per fixture across the tested settings. Process peak working set was 79,630,336 bytes. The detector remains TEST_FIRST as a Factory signal. The experiment is under `data/oss-adoption/runtime/scenedetect`. [Pinned detector source](https://github.com/Breakthrough/PySceneDetect/blob/facff3b7c4db4cd30ffcb7cd17a6d3262ebe2ec2/scenedetect/detectors/adaptive_detector.py)

The same default detector reported zero cuts on both authored Tavi source takes and both 15-second OpenEdit masters. Those are single-take negative controls. The 540×960 sources took 1.28 s each. The 1080×1920 masters took 3.70–3.89 s. The synthetic wraparound false positives still need coverage on real licensed multi-shot fixtures.

On 3 December the comparison added six controlled edits of two Pyxel gameplay captures and an MDN garden shot. Across those six clips and the four synthetic controls, the standard Factory FFmpeg path found 10 of 12 cuts, with zero spurious detections. PySceneDetect defaults found eight cuts and added four false positives. A three-frame minimum found ten and retained all four false positives. Both methods missed the two deliberate jumps between similar views of the same game. Factory also recovered both boundaries of each five-frame insert. Keep the existing detector. [Source revisions, media hashes, per-clip timings and frame positions](PYSCENEDETECT_COMPARISON.json)

## Owned character pose references

The follow-up gesture transfer used Three.js on the CPU to move an original armature with different shoulder positions and segment lengths. The 5-second MP4 had 120 frames at 24 fps. Windows and Ubuntu produced identical landmark bytes. Within each OS the MP4 reproduced byte-for-byte. The existing Creative Library bound the clip with the `action` role and produced a 15-second cut. Twelve decoded cut frames placed both hands at their expected coordinates. Reopening the API/database preserved the cut, the foreign account received 404 for the character, and withdrawing the reference prevented a new export. This run covers authored arm gestures in the image plane. [Cross-platform results](POSE_MOTION_RESULTS.json)

The existing Creative Library froze three original drawings of a fictional figure at rest, waving and presenting. The ordinary reference-cut exporter rendered one five-second shot per pose at 480×480 and 24 fps. Each receipt pinned the source PNG, rights evidence, character ID and version. Frames decoded at 2, 7 and 12 seconds matched the intended source more closely than either alternative on both platforms. Reopening the API and database reproduced the exact receipt and MP4 on each OS. FFmpeg produced different container hashes across operating systems. A second account could neither read the character nor export its packet, and withdrawing a pose blocked new exports. This first fixture verifies still-reference editing. [Pose recipe and receipts](OWNED_POSE_REFERENCE_RESULTS.json)

The follow-up on the #80 checkout combined owned stills and an OpenCV-animated reference with separately licensed Denis and Joe narration. Each 15-second cut repeated with the same digest. Two additional Mark/OpenEdit masters reached local Review and Social Hub simulation. Human voice listening and qualification on other characters remain open. [Runtime measurements and per-master hashes](RUNTIME_QUALIFICATION.md)

## Fifteen seconds of original scene inference

The local RTX 3060 generated 121 distinct 256×256 frames in a single 8 fps shot. At 20 steps with first-frame conditioning and sequential CPU offload, the command finished in 575.91 seconds. The cream faceplate and antenna remained recognizable. The robot's eyes changed shape and briefly closed. The line between the eyes stayed between −0.68° and +2.22° in 113 measurable frames. A separately authored 18° head tilt from the same portrait registered on all 121 control frames. Factory exported the entire 15-second neural take with the existing RU narration on Windows and Ubuntu, checked all 360 delivered frames and replayed each master from reopened storage. The clip contains model-generated images and a separately recorded synthesis track. [Receipts and limits](VACE_MOTION_RESULTS.json) · [Rerun](../LOCAL_VACE_PILOT.md)
