# Pause shortening on Russian stereo dialogue

The [AMI trial](AMI_OVERLAP_20261211.md) found that protecting Silero-detected speech preserved more overlapping English dialogue. This follow-up compares the current Purffle-derived pause planner with the same veto on Russian calls, then checks whether running the existing detector on each source channel adds useful protection.

## Source and method

The audio is from DataHive's *Russian Conversations Sample*, revision `1d22534f5a9ef4a377bc42faeb456d456ce29850`, under CC BY 4.0. Original stereo tracks carry the two participants separately. Among recordings under 6 MiB, the three with the highest published overlap percentage are `ru_000002`, `ru_000005` and `ru_000004`. The latter breaks a metadata overlap tie by file size. The [probe](../../tools/oss-probes/ru_dialogue_stereo.py) verifies the hash of each MP3. Local audition derivatives crop, optionally attenuate one channel, and splice the original recordings. The repo publishes measurements without the recordings or their transcripts. [Dataset](https://huggingface.co/datasets/datahiveai/russian-conversations-sample) · [Pinned inputs](https://huggingface.co/datasets/datahiveai/russian-conversations-sample/tree/1d22534f5a9ef4a377bc42faeb456d456ce29850/preview) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

The reference uses the independent native WebRTC VAD on each original physical channel at 48 kHz, mode 2, in 20 ms frames. It lifts the 99.5th-percentile amplitude toward −12 dBFS by up to 24 dB, joins flagged runs separated by at most 100 ms, and drops resulting spans shorter than 100 ms. The conjunction of the channel labels estimates simultaneous speech. This is an acoustic activity proxy. Background sounds and detector timing can affect the counts, and the dataset provides no human word alignments.

Each call contributes three disjoint 30-second windows from its first four minutes. Eligible windows have at least three seconds of reference activity on each side and ten seconds total. The control is the lowest-overlap eligible window with an internal gap of at least 600 ms. The other two windows have the most overlap among the remaining eligible windows. Two recordings have continuous reference activity in most windows, so the gap criterion is applied to controls. The quieter variant applies an additional −18 dB to the side with lower reference-active RMS in the original window. The other side and all source timestamps are preserved. Both versions use the same reference.

The trial runs on Windows x64, Intel Core i7-10870H, using Factory's CPU `small` int8 model with four threads and Russian selected. The S1 mono filter, coverage recovery, transcript reader, 30 fps pause planner and stereo output filter all come from Factory. [ASR preparation](../../factory/backend/pipeline/prepare.py) · [Pause planner and FFmpeg graph](../../factory/backend/review/pause_cuts.py)

| Mode | Cut rule |
|---|---|
| Factory | Plan from transcript words and uncovered activity. |
| Mono Silero | Narrow that plan using the existing transcript's Silero intervals. |
| Per-channel Silero | Narrow the same plan using the union of the mono intervals and Silero intervals from each original channel at its actual gain. |

Both vetoes use 150 ms edge padding and keep residual cuts of at least 300 ms. The per-channel variant adds two 16 kHz VAD passes with no extra transcription. Every output uses the existing FFmpeg audio graph and verifies the exact number of 48 kHz samples and two channels. “Speech removed” counts each instant only once, while “quiet side alone” excludes simultaneous activity on the other channel. The receipt gives the call offset in seconds. Activity and cut frames are relative to the 30-second input window. Durations use integer microseconds.

The separate-channel ASR spot check found distinct Russian words with 140 and 150 ms of concurrent word intervals in the window beginning at 90 s in `ru_000002`. At window time 17.80–18.36 s, independent transcription of the original left channel recognized another word. The current planner removed the whole interval in the attenuated version and the mono veto removed 460 ms. The per-channel veto kept the interval intact. These are spot checks against separate original-channel transcriptions. Aggregate scores use the WebRTC reference above.

## Results

Nine disjoint windows contribute 270 s of original stereo audio, including 105.14 s of estimated simultaneous activity. The same 270 s run again with the side reduction. The quieter side was left in seven windows and right in two. Its RMS across reference-active intervals ranged from −41.14 to −36.10 dBFS after attenuation. [Per-window measurements and hashes](RU_DIALOGUE_STEREO_20261211.json)

| Input | Mode | Length trimmed | Estimated speech removed | Estimated simultaneous speech removed | Estimated quiet-side speech removed while other side inactive |
|---|---|---:|---:|---:|---:|
| Original | Factory | 69.30 s | 47.34 s | 11.27 s | 30.90 s |
| Original | Mono Silero | 38.57 s | 21.43 s | 1.41 s | 19.45 s |
| Original | Per-channel Silero | 36.47 s | 19.84 s | 1.41 s | 17.89 s |
| One side −18 dB | Factory | 80.53 s | 58.57 s | 15.64 s | 36.20 s |
| One side −18 dB | Mono Silero | 43.70 s | 26.67 s | 2.14 s | 23.88 s |
| One side −18 dB | Per-channel Silero | 39.50 s | 23.06 s | 2.13 s | 20.29 s |

With one side attenuated, mono Silero retained 13.50 s more estimated simultaneous speech than Factory. Per-channel Silero retained a further 3.61 s of estimated speech overall, 3.59 s when only the quieter side was flagged active, and 0.013 s of simultaneous speech. It reduced shortening by 4.20 s relative to the mono veto. The extra extraction and VAD passes took a median 0.54 s per 30 s input on this machine.

The `ru_000004` window at 180 s accounts for 11.60 of the 20.29 s of flagged quiet-side-only speech removed after the channel veto. Separate ASR on the original left channel found one Russian token of at least two characters with confidence at least 0.70, outside those cuts. Without that window, the quiet-side-only removal was 23.39 s for Factory, 12.28 s for mono Silero and 8.69 s for per-channel Silero. Review the residual audio by hand before interpreting the aggregate durations as word loss.

All 54 PCM renders matched the original stereo samples exactly in the kept ranges, with frame-aligned lengths. The unattenuated channel was byte-identical across each input pair. Six repeated inputs produced identical transcript hashes, cut proposals and rendered WAV hashes. Ninety-one focused tests passed on Windows across ASR coverage, preparation and Review pause cutting.

## Decision

**RUNTIME_TESTED** for the bundled Silero on Russian dialogue. **TEST_FIRST** for an optional dialogue-specific policy. The mono veto retained much more simultaneous activity and the per-channel veto recovered additional speech from the isolated quieter side. The latter still removed an estimated 20.29 s of speech solely on the quieter side, chiefly from one call window. The [saved narration replay](AMI_OVERLAP_20261211.md#decision) also shows that applying the veto broadly removes most useful shortening for narration. Review rollout requires human-reviewed residual edges and a saved-version acceptance run with a separate narration control.

## Reproduce

Install the research-only reference dependency in an isolated target and add it to `PYTHONPATH` for the process. The Windows CPython 3.11 x64 wheel for `webrtcvad-wheels==2.0.14` has SHA-256 `0d9ad6ef4ef7c89228469df52a4657886055a9f1ab036ede09400e2279ac5c70`. Its distribution includes the MIT wrapper and the BSD-licensed WebRTC C code. Factory already uses the Silero model bundled by faster-whisper 1.2.1, with ONNX SHA-256 `4cbf549b8326f60f80f2536d9eefeb450a9abe83365a098031c89719f1be17d2`. The evidence records the exact ASR revision, FFmpeg digest, cut frames and audio hashes. [Reference wheel](https://pypi.org/project/webrtcvad-wheels/2.0.14/) · [Reviewed Silero wrapper](https://github.com/SYSTRAN/faster-whisper/blob/v1.2.1/faster_whisper/vad.py)

Place the three pinned MP3s in the assets directory. With Factory's ASR extra, provisioned `small` model and local FFmpeg, run the following command. The new output directory receives the JSON receipt and local stereo audition files.

```powershell
python tools/oss-probes/ru_dialogue_stereo.py --assets data/ru-dialogue-input --models data/models/asr --ffmpeg tools/ffmpeg/bin/ffmpeg.exe --output data/ru-dialogue-benchmark
```
