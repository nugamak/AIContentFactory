# OpenShorts active-speaker qualification — 11 December 2026

**Decision: DEFER automatic switching.** Retain Factory's `GENERAL_SHOT` for two-person material when the operator wants both participants visible. In the fixed interview, the active-speaker crop produced a larger portrait and showed the right person more often than `CENTER`, but also framed the listener in 11 of 89 labelled windows. The film excerpt and the missing-audio control exposed larger failure modes. Factory's existing Review policies remain the delivered feature.

## Sources and runtime

- **SOURCE_REVIEWED.** OpenShorts revision `ef99346820be1e72b29b35e3be23406a7e9bc015`. `active_speaker.py` measures lower-face motion and relative audio RMS over 400 ms windows, abstains below its thresholds, checks whether both participants speak and holds a new target for three votes. `reframe_v2.py` turns crop positions into FFmpeg commands and routes the downstream strategies. Both upstream speaker flags default off. `split_layout.py` supplies the two-face geometry to the full pipeline. The selected code is MIT. The separate cloud terms and any optional detector weights or bundled media require their own qualification. [Active speaker source](https://github.com/mutonby/openshorts/blob/ef99346820be1e72b29b35e3be23406a7e9bc015/active_speaker.py) · [Routing and render source](https://github.com/mutonby/openshorts/blob/ef99346820be1e72b29b35e3be23406a7e9bc015/reframe_v2.py) · [Face geometry source](https://github.com/mutonby/openshorts/blob/ef99346820be1e72b29b35e3be23406a7e9bc015/split_layout.py) · [MIT terms](../../tools/oss-probes/licenses/OpenShorts-MIT.txt)
- **RUNTIME_TESTED.** Ran the pinned OpenShorts motion, attribution, hold and crop-command functions on Windows with Python 3.11.14, OpenCV 5.0.0, NumPy 2.4.6 and FFmpeg 9.0.2. The probe used authored face boxes, CPU decoding and no detector weights, GPU or paid service. The recorded analysis times cover decoding, envelope calculation and participant attribution. They exclude input preparation and final encoding. The upstream automatic face detector, full router and native Linux were outside this trial.
- **INTEGRATED.** Factory already uses the adapted OpenShorts general-shot geometry in Review via PR #106. This trial reused the three current FFmpeg graphs from Factory `e3f9f4c1f45c4a93df01f96f15e673061a6a5b4e`. No new Factory mode or dependency was needed. ClipsAI's earlier source review identified a detector plus token-gated diarization path. This trial added no ClipsAI execution. [Integrated static framing](OPENSHORTS_REVIEW.md) · [ClipsAI comparison](CONNECTED_SOURCE_TRIALS.md)

The [timing and playback receipt](ACTIVE_SPEAKER_QUALIFICATION_20261211.json) contains the original and prepared SHA-256 values, source ranges, face boxes, exact speech labels, per-window decisions and output hashes. The media and derived videos stay local.

| Fixture and source range | Reference method | Licence and attribution |
|---|---|---|
| Wikimania 2026 Virtual Room Interviews, first 1,259 prepared frames at 30 fps | Inspected source frames and aligned the turn with a local speech timing guide. Marked conservative speech intervals around the two speakers. | Michael Barbereau/Zakaria, CC BY-SA 4.0. [Recording](https://commons.wikimedia.org/wiki/File:Wikimania_2026_%E2%80%93_Virtual_room_Interviews.webm) |
| Tears of Steel bridge dialogue, 28.0–42.4 s | Inspected the two-shot and used the official English timed captions. Excluded pauses and uncertain turn edges. | Blender Foundation, CC BY 3.0 with the publisher's credits guidance. [Film terms](https://mango.blender.org/about/) · [Recording](https://commons.wikimedia.org/wiki/File:Tears_of_Steel_1080p.webm) · [Timed captions](https://media.xiph.org/tearsofsteel/subtitles/TOS-en.srt) |
| Entrevista 1, 0–20 s | Two opaque masks and moving camera. Scored routing behavior only, without speech labels. | GoDie45, CC BY-SA 4.0. [Recording](https://commons.wikimedia.org/wiki/File:Entrevista_1.webm) |

## Results

| Fixture | Raw correct / wrong / abstained | After hold, correct / wrong | Raw votes | Conversation gate | CPU analysis |
|---|---:|---:|---:|---|---:|
| Wikimania | 59 / 13 / 17 | 78 / 11 of 89 | 81 of 105 | Enabled | 0.929 s |
| Tears of Steel | 14 / 4 / 6 | 15 / 9 of 24 | 25 of 36 | Enabled | 0.436 s |
| Entrevista 1 | Unlabelled | Unlabelled | 39 of 50 | Enabled | 0.680 s |
| Wikimania with a silent AAC track | Control | Control | 1 of 105 | Stayed off | — |
| Wikimania with the audio stream removed | Control | Control | 100 of 105 | Enabled | — |

At 5 seconds the forced crop shows the listener, at 16 seconds it shows the speaker and at 29 seconds it has switched to the participant answering. The interview hold made four switches where the reference across the labelled intervals has one change of speaker. Missing audio supplies an empty envelope, so upstream attributes by motion alone. The silent AAC file retains 104 envelope windows and exposes one unguarded final video window.

| Framing | Interview visible / 89 | Film visible / 24 | Mean interview face height when visible |
|---|---:|---:|---:|
| Factory CENTER | 53 | 6 | 100 px |
| Factory FIT_BLUR | 89 | 24 | 33 px |
| Factory GENERAL_SHOT | 89 | 24 | 43 px |
| OpenShorts speaker crop, forced for comparison | 78 | 15 | 103 px |

Visibility is a geometric estimate at the centre of each labelled window. A participant counts as visible if the crop retains at least 90% of their authored face-box width. The score does not infer a live box or measure identity. A close crop can improve face size when the target is correct. The wide Factory graph retained both choices across these labelled windows.

FFmpeg generated four 270×480 interview MP4s using the same decoded input. Each output had 1,259 frames and preserved the SHA-256, presentation timestamp, decoding timestamp and duration for each of the 1,968 original AAC packets. The dynamic output exercised the original `dedupe_sendcmd_lines` with FFmpeg's `sendcmd` and `crop@c`. Render observation and the audio receipts cover the panel. The other fixtures exercised the signal and geometry only. Three Factory render regression cases from `tests/test_s2_approval_render.py` passed locally on Windows. The external media trial ran locally, outside the standard hosted suite.

## Reproduce the comparison

Use the exact original media in the receipt. Select the recorded source ranges, preserve source dimensions, and prepare CFR 30 fps H.264 with CRF 17 and AAC at 160 kb/s. Match the prepared frame counts before comparing. Run the pinned `decode_activity`, `audio_envelope`, `normalise_activity`, `attribute_windows`, `is_conversation`, `hold` and `speaker_xs` functions with the receipt's face boxes. Use the complete 400 ms windows wholly inside the labelled ranges. Generate the silent control with FFmpeg `volume=0` and the absent-audio control with `-an`, stream-copying video in both cases.

Render the same panel using `framing.graphs(270, 480, 30, "boxblur=24:2", clip_edit=True)`. For the fourth cut, feed the pinned `dedupe_sendcmd_lines` the generated horizontal trajectory and drive a full-height crop with `crop@c` before scaling to the same canvas. Compare the streams with `ffprobe -show_streams` and the stream-copy audio payloads with `ffmpeg -i <file> -map 0:a:0 -c:a copy -f hash -hash sha256 -`. Use `-copyts` during render to carry source audio timestamps into each control output.

Reopen automatic switching only after the candidate can fall back to the wide view on missing audio and uncertain face tracking. Validate that behavior on labelled turn changes, overlapping speech and camera motion before proposing a versioned Review mode.
