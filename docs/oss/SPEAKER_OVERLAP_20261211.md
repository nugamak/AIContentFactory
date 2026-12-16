# Tracked active-speaker attribution during overlapping dialogue

**DEFER automatic close framing.** The current wide framing remains the usable Review choice for interruptions. In the held-out natural dialogue, the combined probe made one-person crop decisions in two of four annotated overlap windows despite fresh boxes for both faces. Better detections and stable IDs address geometry. The overlap decision needs independent evidence.

## What ran

- **Detection and association.** Reused MediaPipe FaceDetector `VIDEO` mode with the BlazeFace Full Range weight from the preceding probe. MediaPipe `1.3.0` is pinned to `dd1d0716a979cc3c94803df6c65c0cde3c53726e`, and the Apache-2.0 weight to `6bc74b6a14695b84caafcfb763b14ee633f02f60`. Norfair `2.3.0` at `e517b4236f6b67a6ecf342f5df1fccb7788dbc54` supplies IoU association, tracking IDs and the past detection of each track. Its code is BSD-3-Clause. A stale prediction cannot satisfy the gate. The experiment requires the same pair of freshly detected tracks on at least 8 of 10 frames in a window. [MediaPipe model](https://huggingface.co/litert-community/MediaPipe-FaceDetector-BlazeFace-Full-Range/tree/6bc74b6a14695b84caafcfb763b14ee633f02f60) · [Norfair tracker source](https://github.com/tryolabs/norfair/blob/e517b4236f6b67a6ecf342f5df1fccb7788dbc54/norfair/tracker.py)
- **Attribution.** Reused the published LR-ASD AVA checkpoint and upstream model at `1b6dcd2d8fc2895683de6508ec6294ec47d388ca`. The probe verifies the earlier audited source and checkpoint and reuses its CPU MFCC, chunked inference and score contract. The experimental input crop follows the detected boxes with the same grayscale geometry as the earlier fixed-box test. Missing crops can fill the model context. They supply no evidence of a current face. Select a single speaker only when exactly one track has a nonnegative mean speech logit. [Earlier matched LR-ASD evidence](https://github.com/nugamak/AIContentFactory/blob/b4439c59da1f19305623fc0f3aed147044f66a6e/docs/oss/NEURAL_SPEAKER_ATTRIBUTION_20261211.md) · [LR-ASD revision](https://github.com/Junhua-Liao/LR-ASD/tree/1b6dcd2d8fc2895683de6508ec6294ec47d388ca)
- **Motion baseline.** Ran the original OpenShorts mouth-motion and audio-energy signal from `ef99346820be1e72b29b35e3be23406a7e9bc015` with median boxes from the same tracked faces. The comparison uses the common 400 ms windows before any speaker hold or smoothing. [OpenShorts source](https://github.com/mutonby/openshorts/blob/ef99346820be1e72b29b35e3be23406a7e9bc015/active_speaker.py)

The three isolated Windows CPU phases use Python 3.11.14. MediaPipe uses its CPU delegate. Norfair uses NumPy 1.26.4 and SciPy 1.17.1. LR-ASD uses PyTorch 2.15.0+cpu, NumPy 2.4.6 and two Torch threads. FFmpeg 9.0.2 prepares the fixture clock and the final fallback. The probe runs in its own local environment.

## Source material and labels

**Controlled overlap.** The two voices come from independently marked solo passages of *Wikimania 2026 Virtual Room Interviews*. The left picture and voice start at 25.6 s. The right picture and voice start at 2.4 s. The two 6.4 s original control excerpts preserve the original listener picture. A third picture uses the original left sequence plus the active right region during 1.2–5.2 s. The overlap pulse is mixed at equal RMS and with the right stem 12 dB lower. A mute version uses the same overlap picture. These are known overlapping source passages. Each 400 ms window retains the declared source assignment even during a short natural space between words. [Original recording and CC BY-SA 4.0 attribution](https://commons.wikimedia.org/wiki/File:Wikimania_2026_%E2%80%93_Virtual_room_Interviews.webm)

**Natural overlap.** The held-out 12.8 s sample uses IFADV DVA1A/DVB1B from 94.0 s, with the original synchronized video views placed side by side and the recorded stereo audio kept. The sources follow the University of Amsterdam release for © 2007 Nederlandse Taalunie under GPLv2 or later. This use is bounded to local R&D. The PR contains numeric evidence without media or transcripts. The selected interval was the earliest 32-window excerpt after 90 s with at least four windows each of left-only, right-only and concurrent speech. A concurrent label requires at least 100 ms of simultaneous aligned word intervals. A solo label requires at least 200 ms on the active side and at most 50 ms on the other side. Ambiguous windows were excluded. The word timings are the publisher's forced alignment of a human transcription. As an independent channel check, the expected headset channel was louder in 18/18 annotated solo windows. The AMI v1.6.2 annotation endpoint supported ranged access, but its tested video and audio endpoints returned HTTP 503. [IFADV publication, attribution and rights](https://www.fon.hum.uva.nl/IFA-SpokenLanguageCorpora/IFADVcorpus/) · [DVA1A alignment](https://www.fon.hum.uva.nl/IFA-SpokenLanguageCorpora/IFADVcorpus/Annotations/awd/DVA1A_aligned.stg) · [AMI distribution](https://groups.inf.ed.ac.uk/ami/download/)

## Results

| Reference window | Tracked LR-ASD | OpenShorts motion rule |
|---|---|---|
| English solo controls, 30 | 11 correct close, 1 wrong close, 18 wide | 10 correct close, 10 wrong close, 10 wide |
| Controlled equal overlap, 10 | 8 wide, 2 false close | 0 wide, 10 false close |
| Controlled quieter-right overlap, 10 | 9 wide, 1 false close | 1 wide, 9 false close |
| Silent overlap picture, 15 | 15 wide | 15 wide |
| Dutch natural solo, 17 | 16 correct close, 1 wide | 4 correct close, 13 wide |
| Dutch natural overlap, 4 | 2 wide, 2 false close | 0 wide, 4 false close |
| Dutch natural quiet, 4 | 4 wide | 4 wide |

Both face tracks met the fresh-pair rule in all 75 scored English windows and all 31 scored Dutch windows. The LR-ASD MFCC clock ended one video frame early in each clip, leaving one final 400 ms window outside the matched comparison. The IFADV set also has six ambiguous windows. Inference and feature extraction took about 18 s for each 6.4 s control and 35.8 s for the 12.8 s natural excerpt.

The wide preset has no one-person crop decisions. For an optional automatic close-up the next qualification needs a ready audio overlap signal that can reject the two false-close windows in the natural sample and preserve useful close shots on separate solo recordings.

The isolated IFADV render used Factory's `FIT_BLUR` graph to deliver a 270×480 master with 320 video frames. Both headset channels and all 151 PCM packet payload hashes, PTS, DTS and durations matched the source. [Checksums, timing and window decisions](SPEAKER_OVERLAP_RESULTS.json)

## Replay

Prepare either the previous Wikimania panel bytes or the three official IFADV clips listed in the [receipt](SPEAKER_OVERLAP_RESULTS.json). Both preparers write a fixture manifest alongside the local media in an empty output directory. The IFADV tool selects the window from the aligned word tiers before it reads the videos. Its FFmpeg requests seek directly to the selected interval.

```powershell
python tools/oss-probes/prepare_speaker_overlap.py --panel $Panel --ffmpeg $FFmpeg --output-dir $Work
python tools/oss-probes/prepare_ifadv_overlap.py --alignment $Alignment --camera-a $LeftCamera --camera-b $RightCamera --audio $Stereo --ffmpeg $FFmpeg --output-dir $Natural
```

In the corresponding isolated environments, run the three phases against each resulting manifest. Materialize the [pinned prior probe](https://github.com/nugamak/AIContentFactory/blob/b4439c59da1f19305623fc0f3aed147044f66a6e/tools/oss-probes/native_active_speaker.py) with its Git bytes and use the exact LR-ASD checkpoint and MFCC paths from its earlier receipt. For the motion baseline, materialize the pinned OpenShorts file and put OpenCV in the local inference environment.

```powershell
python tools/oss-probes/active_speaker_overlap.py detect --fixtures $Fixtures --model $BlazeFace --output $Detections
python tools/oss-probes/active_speaker_overlap.py track --fixtures $Fixtures --detections $Detections --output $Tracks
python tools/oss-probes/active_speaker_overlap.py score --fixtures $Fixtures --tracks $Tracks --prior-probe $Prior --source $LR --mfcc $MFCC --ffmpeg $FFmpeg --output $Score
python tools/oss-probes/active_speaker_overlap.py compare_motion --fixtures $Fixtures --tracks $Tracks --score $Score --openshorts $OpenShorts --ffmpeg $FFmpeg --output $Motion
```

Use the existing `framing.graphs(270, 480, 25, "boxblur=24:2", clip_edit=True)` with `FIT_BLUR` for the wide comparison. Map source audio with `-copyts -map 0:a:0 -c:a copy`, and compare packet PTS, DTS, duration and SHA-256 using FFprobe.
