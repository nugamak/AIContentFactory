# CPU active-speaker attribution for vertical clips

Factory Review currently offers fixed centre framing, full-width fit with blur, and an enlarged wide shot with blur. The earlier OpenShorts trial showed that a close active-speaker crop can make faces larger and can also follow the listener. This follow-up compares two ready audio-visual models on the same prepared clips, face boxes and 400 ms windows. [OpenShorts qualification and Factory render receipts](https://github.com/nugamak/AIContentFactory/blob/013cae8f89687ef1492b1fb71d0d97ab92ae571a/docs/oss/ACTIVE_SPEAKER_QUALIFICATION_20261211.md)

## Source review and rights

| Candidate | Verified component | License, dependencies and decision |
|---|---|---|
| [Light-ASD](https://github.com/Junhua-Liao/Light-ASD/tree/ed38c232de5efe0261dbd68627c0ade7cdfe14eb), `ed38c232de5efe0261dbd68627c0ade7cdfe14eb` | `Columbia_test.py` inputs and scoring, `model/{Model,Encoder,Classifier}.py` feature encoders and recurrent fusion, `loss.py` class-1 score path, published `weight/pretrain_AVA_CVPR.model` | MIT repository. The AVA checkpoint is 4,175,289 bytes. **RUNTIME_TESTED, DEFER** for automatic reframing. |
| [LR-ASD](https://github.com/Junhua-Liao/LR-ASD/tree/1b6dcd2d8fc2895683de6508ec6294ec47d388ca), `1b6dcd2d8fc2895683de6508ec6294ec47d388ca` | Same demo path and MFCC geometry. `model/{Model,Encoder,Classifier}.py` adds learned audio-visual fusion and a detector head. Used `weight/pretrain_AVA.model`. | MIT repository. The AVA checkpoint is 3,426,337 bytes. **RUNTIME_TESTED, TEST_FIRST** with tracked faces and wide fallback. |
| [light-asd-cpp](https://github.com/kantippayamontri/light-asd-cpp/tree/ea16a2dce0540dd18a86adc13535ce8e3145ba2f), `ea16a2dce0540dd18a86adc13535ce8e3145ba2f` | `src/asd_model.cpp` uses ONNX Runtime. `scripts/export_onnx.py` exports a softmax-based output with a different score contract from the tested raw-logit path. `scripts/download_models.sh` refuses its unreleased binary bundle. | MIT code. The optional SCRFD model terms are research/noncommercial according to the port's model inventory. Verified source and CMake configuration. Windows compilation and ONNX inference remain untested. **SOURCE_REVIEWED, DEFER** the bundled route. [Model terms](https://github.com/kantippayamontri/light-asd-cpp/blob/ea16a2dce0540dd18a86adc13535ce8e3145ba2f/MODEL_LICENSES.md) |
| [OpenShorts](https://github.com/mutonby/openshorts/blob/ef99346820be1e72b29b35e3be23406a7e9bc015/active_speaker.py), `ef99346820be1e72b29b35e3be23406a7e9bc015` | Reused the earlier executed raw mouth-motion and audio vote as the benchmark baseline. At the newer reviewed revision `8779f2e6dd15e7ded49e63a41e964977025a3cd8`, `active_speaker.py` still has Git blob `a3147f3fadc1b3254ab5389e2eb96bde38ca4f47`. | MIT core. The separately licensed cloud code was outside this evaluation. Factory's integrated wide-frame geometry already came from OpenShorts. |

Both Python checkpoints came from the pinned upstream repositories and were used locally. The AVA annotation license and the rights to underlying footage are separate. Redistribution clearance for model weights or derived exports remains outside this evaluation. TalkSet weights, the optional face detector and demonstration media were excluded. [AVA data terms](https://sites.research.google/gr/ava/download/)

## Matched Windows runtime

Used Python 3.11.14, PyTorch 2.15.0+cpu, NumPy 2.4.6, SciPy 1.17.1, python_speech_features 0.6 and FFmpeg 9.0.2 on an Intel Core i7-10870H, with two Torch threads per process. The isolated probe runs the upstream encoders, fusion and checkpoint classifier weights using the CPU API. It pins the Python modules and checkpoint byte hashes, then loads tensors with `weights_only=True`. The probe supplies the two fixed grayscale tracks and FFmpeg's 16 kHz mono analysis signal. The Factory stereo source and rendering path are unaffected.

The interview is the first 1,259 prepared frames of *Wikimania 2026 Virtual Room Interviews*, Michael Barbereau/Zakaria, CC BY-SA 4.0. The film excerpt is 28.0–42.4 s of *Tears of Steel*, Blender Foundation, CC BY 3.0 with the publisher's credits guidance. Only numeric results and source references are published here. [Interview](https://commons.wikimedia.org/wiki/File:Wikimania_2026_%E2%80%93_Virtual_room_Interviews.webm) · [Film](https://commons.wikimedia.org/wiki/File:Tears_of_Steel_1080p.webm) · [Film terms](https://mango.blender.org/about/)

The benchmark averages the upstream scores from 1–6 second inference chunks. A 400 ms window yields a single face only when exactly one track has a nonnegative mean raw class-1 logit. Score tables use the original single-speaker labels. Dual-positive and zero-positive windows count as abstentions. The model crop approximates the demo geometry with fixed FFmpeg crops. This comparison uses the OpenShorts raw votes before its hold logic.

| Raw vote | Interview correct / wrong / abstained | Film correct / wrong / abstained | Combined |
|---|---:|---:|---:|
| OpenShorts | 59 / 13 / 17 | 14 / 4 / 6 | 73 / 17 / 23 |
| Light-ASD | 55 / 1 / 33 | 11 / 0 / 13 | 66 / 1 / 46 |
| LR-ASD | 66 / 0 / 23 | 16 / 0 / 8 | 82 / 0 / 31 |

LR-ASD corrected more windows than the OpenShorts raw rule and made zero wrong selections in these 113 labelled windows. The 31 abstentions would require a wide fallback or a separately tested hold policy. The existing Factory wide preset kept the labelled face visible in all 113 windows. This trial adds a candidate for a close crop, with no integrated Review change. [Per-window decisions and run metadata](NEURAL_SPEAKER_ATTRIBUTION_20261211.json)

Both models abstained in every complete window with the analysis signal muted, including windows outside the labelled regions. With audio delayed by 1.2 seconds, LR-ASD still matched 72 of the original 113 visual labels and Light-ASD matched 52, with three wrong selections. A high score can persist during desynchronization. Both models produced one fewer complete window per clip than OpenShorts after the video and MFCC lengths were aligned. All 113 labelled windows remained covered.

Original-signal CPU inference and MFCC extraction took 50.7 s for LR-ASD and 61.4 s for Light-ASD on the 14.4 s film. The 42 s panel took 142.7 s and 180.2 s, respectively. The processes overlapped on the test machine, so these are observed run times. Isolated throughput, RAM peak and accelerated performance remain to be measured. A second LR-ASD film run with the pinned published reference preserved every call in all three audio variants.

## Replay

Use the [pinned earlier JSON receipt](https://github.com/nugamak/AIContentFactory/blob/013cae8f89687ef1492b1fb71d0d97ab92ae571a/docs/oss/ACTIVE_SPEAKER_QUALIFICATION_20261211.json) as `--reference`. Prepare the two H.264/AAC excerpts using its source URLs, ranges and encoding settings. The probe expects `steel-trial.mp4` and `wikimania-trial.mp4` under `--assets` and validates their digests. Give `--source` a local directory with the selected model's exact pinned `model/{Model,Encoder,Classifier}.py` and official checkpoint basename. Give `--mfcc` the local parent directory containing `python_speech_features` 0.6. The tested [PyPI source distribution](https://pypi.org/project/python-speech-features/0.6/) has SHA-256 `a0aebf746464bc929dc3162cb369d7ff967c398c5120ddf5fb40a65f01b92b11`.

```powershell
python tools/oss-probes/native_active_speaker.py --model lr --cases steel wikimania --source $PinnedLR --assets $Prepared --reference $Reference --mfcc $Mfcc --ffmpeg $FFmpeg --output $Receipt
```

Run again with `--model light` and the Light-ASD source path. Neither tool execution nor a future automatic crop is part of the hosted Factory test suite. A real user-facing qualification would need uncertain/missing-face and missing-audio fallbacks, moving tracks, overlap and RU/EN interview tests, plus rendered and reopened Review clips. Use the existing wide mode for two-shots in the meantime.
