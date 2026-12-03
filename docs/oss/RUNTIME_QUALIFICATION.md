# Runtime qualification on the PR 80 feature head

The trials below used `5d1cb46e2332da7d6a0eb3af4f280856d6ba3b1e`. The shipped addition is the optional authored-gesture exporter. The following measurements concern independent local trials using its Creative Library workflow and other existing Factory entry points. [Gesture exporter](../../tools/pose-motion/README.md) · [Measured results and source pins](RUNTIME_QUALIFICATION.json)

## Narrated characters

Two approved Piper WAVs entered Avatar Studio with their own recording permissions. Mark animated the authored Tavi rig on an RTX 3060 Laptop GPU. OpenEdit produced two 1080 × 1920 masters, each with 450 frames over 15 seconds. Browser Review played both masters to the end and Social Hub recorded two local X simulations.

| Master measurement | Russian, Denis | English, Joe |
|---|---:|---:|
| Audio lag versus input WAV, samples at 16 kHz | 0 | 0 |
| Waveform correlation | 0.99787 | 0.99946 |
| Offline Whisper small word edits on one utterance | 1 of 10 | 1 of 14 |
| Decoded source-to-master mouth-area correlation | 0.99667 | 0.99689 |

The best source-to-master visual match occurred at zero frames on both clips. Mouth-area tracking measures coarse timing. Human-rated naturalness and individual phoneme accuracy remain open. The local listening sheet and wheel/model provenance are documented in the [voice results](OSS_REAL_INFERENCE_RESULTS.md) and [rights review](OSS_LICENSE_AND_MODEL_RIGHTS.md).

An independent caption trial supplied the local Whisper decoder with the character name in the appropriate language on 20 previously hashed WAVs. Joe's word edits dropped from six to two over 56 reference words. Denis stayed at eight errors over 43 words. Russian eSpeak rose from 29 to 30. English eSpeak remained at zero. None of the 16 clips whose script lacked the name acquired a false mention. This corpus covers one character name. Keep the existing decoder defaults pending a broader test of an optional character dictionary.

## Deforming original artwork

The artist supplied the neutral drawing, two arm chains and the occlusion order of one fictional character. OpenCV warped the neutral limb layers to two authored target gestures. A rigid-length baseline scored 0.675 and 0.661 on changed-region intersection-over-union. Allowing longitudinal scaling to reach both endpoints scored 0.949 and 0.947. The protected head and torso retained all their pixels. Both systems reproduced identical decoded RGB values for the two target images. Windows rendered the five-second clip in 6.17 seconds and Ubuntu in 4.17 seconds. The MP4 bytes differed between platforms. [Original target fixtures](OWNED_POSE_REFERENCE_RESULTS.json) · [OpenCV core license](https://github.com/opencv/opencv/blob/40738fb16ceddb5fb3fea747585f7ce6abb0605b/LICENSE)

The normal Windows `factory creative-cut` command then rendered a neutral still, a five-second animated action and a presentation still with an independently licensed narration in two different accounts. Each 15-second cut replayed byte-for-byte in a fresh CLI process. A foreign character read returned 404 and withdrawing the action prevented another export. On two moving target frames, changed-region IoU against a decoded neutral baseline fell to 0.821 and 0.869 after compression and scaling. Against the original neutral artwork it measured 0.654 and 0.749. The final voice waveforms correlated above 0.996 with zero sample lag. These cuts carry reference-edit receipts. Review approval is a separate step.

## VACE on a 6 GiB device

Bounded reads of the two pinned GGUFs supplied the complete tensor directories. Shape-only PyTorch models matched all 1,264 named transformer tensors and 242 unique UMT5 encoder tensors after applying the installed Diffusers and GGUF name maps. Small real Q4_K, Q5_K and Q6_K samples were tested locally on CPU and CUDA. [Candidate file manifest](VACE_GGUF_PREFLIGHT.json) · [Pinned upstream compatibility code](https://github.com/Teriks/dgenerate/blob/198da770c171eb6c47e66e8d6817cb3fc580cbef/dgenerate/pipelinewrapper/ggufcompat.py)

The Q6_K token embedding occupies 861,450,240 bytes on disk. The reviewed loader expands non-linear modules, including this embedding. Its default bf16 tensor alone requires 2,100,297,728 bytes. A file-backed lookup trial read the four unique rows for a ten-token batch and decoded 13,440 packed bytes. A one-block test encoder gave exactly the same output as dense lookup using those eight available real rows on CPU and CUDA. The test block used synthetic parameters. Total process memory, whole-model inference and video quality still need measurement with the complete authorized model set. [Upstream assignment path](https://github.com/Teriks/dgenerate/blob/198da770c171eb6c47e66e8d6817cb3fc580cbef/dgenerate/pipelinewrapper/uris/textencoderuri.py#L1595-L1643)

## Keyboard and recovery

In the Russian and English interfaces, keyboard input opened the native file chooser, bound the generated action with rights evidence and saved the character revision. The accessibility tree announced both operations. Real screen-reader speech remains open. On Windows, two simultaneous CLI exports to one destination produced one complete output. A failed encoder left the destination available for a successful retry.
