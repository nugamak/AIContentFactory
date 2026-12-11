# Pause shortening on overlapping meeting speech

Factory's “Shorten long pauses” uses word timestamps and uncovered speech intervals from the bound transcript. This trial checks how often its proposed cuts intersect an independent reference when participants speak over each other. It also compares two ways to narrow those cuts using components already available to Factory. [Production pause planner](../../factory/backend/review/pause_cuts.py)

## Corpus and source identity

AMI Consortium and University of Edinburgh, *AMI Meeting Corpus*, CC BY 4.0. Carletta et al. describe the recording and annotation procedure. The assessment uses only the mixed headset audio and the per-channel word timing files for `ES2004a`, `IS1009a` and `TS3003a`. The English orthographic transcripts are manually produced, with corpus-provided temporal alignments. Those alignments supply an independent reference and can have timing error. [Corpus and licence](https://groups.inf.ed.ac.uk/ami/corpus/) · [Carletta et al., 2006](https://doi.org/10.1007/11677482_3) · [Transcription guidelines](https://groups.inf.ed.ac.uk/ami/corpus/Guidelines/speech-transcription-manual.v1.1.pdf)

The official download supplied `ami_public_manual_1.6.2.zip`. The audio came from the pinned FluidInference public mirror at `722d8891643e1e4dc62cfd0d198fa05a1646c3cc` after the original signal host returned HTTP 503. Each mono PCM16, 16 kHz file matched the mirror's SHA-256. The receipt includes the annotation archive digest and all three audio digests. The derivative local audition WAVs crop and splice the original files. The repository contains benchmark code, timing and measurements. [Manual release](https://groups.inf.ed.ac.uk/ami/download/) · [Audio mirror at the recorded revision](https://huggingface.co/datasets/FluidInference/ami-corpus-mirror/tree/722d8891643e1e4dc62cfd0d198fa05a1646c3cc/sdm) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

## Comparison

The [Windows benchmark](../../tools/oss-probes/ami_overlap.py) divides the first ten minutes of each meeting into disjoint 30-second windows. It uses reference timing to choose two eligible windows with the most overlap and one eligible low-overlap control per recording. Eligible windows have at least ten seconds of annotated speech and a 600 ms reference gap. The modes all receive the same audio and baseline cut proposal. The third meeting, `TS3003a`, was added after the initial two-meeting comparison as a held-out check of the fixed rules.

The baseline runs the installed Factory CPU `small` int8 model with its existing coverage recovery and transcript conversion. Then it calls the Pause Cuts planner from #142. Two diagnostic variants cap removal to this same proposal and apply an additional veto.

- **Silero:** protect the existing detected speech spans plus the same 150 ms edge padding.
- **Combined:** also protect the signal outside FFmpeg `silencedetect` intervals measured at −42 dBFS with a 300 ms minimum quiet interval.

Both variants discard a residual cut shorter than 300 ms. The two thresholds are fixed trial settings. The measurement counts the labelled word intervals from any speaker that lose at least 100 ms. It also measures how much marked simultaneous speech is removed, with speakers counted once per instant. The ASR edge-error comparison uses unambiguous exact-token matches started within half a second of the same reference word. That subset is a diagnostic of timing and does not estimate overall word error rate.

## Results

The nine windows contain 270 seconds of real meeting audio and 30.41 seconds of annotated simultaneous speech. At least one edge differed by 100 ms or more for 216 of the 397 unambiguous word matches. The six windows from the first two meetings produced identical transcripts and baseline cut plans on repeat. A separate check confirmed that each variant's removed intervals are contained in the preceding mode's removed intervals in all nine windows. [Window and cut receipts](AMI_OVERLAP_20261211.json)

| Mode | Removed time | Annotated simultaneous speech removed | Labelled words losing at least 100 ms |
|---|---:|---:|---:|
| Factory | 68.97 s | 3.470 s | 52 |
| Silero veto | 41.47 s | 0.513 s | 11 |
| Silero and FFmpeg veto | 22.53 s | 0.200 s | 6 |

Across the six high-overlap windows, the counts were 37, 9 and 6. The corresponding counts in the three low-overlap controls were 15, 2 and 0. On held-out `TS3003a`, the counts were 15, 3 and 3, with 23.47, 13.63 and 13.30 seconds removed.

The `IS1009a` control had a 1.373-second intersection between a Factory cut and a channel-D word interval. The mixed headset audio over that interval had RMS −18.56 dBFS. The combined veto preserved the whole interval. In `ES2004a` a second preserved intersection lasted 1.243 seconds with RMS −23.93 dBFS. These spot checks verify that the joint timestamp and signal evidence is stronger than an annotation intersection alone. The receipt records the exact source offsets and measured levels. The local audition ZIP preserves the complete original, Factory cut and candidate outputs for two windows with attribution.

## Decision

**TEST_FIRST** for a dialogue-specific Silero veto in Review. It can reuse transcript speech spans. In AMI it lowered the labelled loss count by about 79% while preserving about 60% of the current time savings. The FFmpeg signal veto recovered more reference speech in the first two meetings at a larger cost in missed shortening. Its held-out loss count was the same as Silero alone. An exact replay on the four saved English and Russian LibriVox narration edits reduced trimming from 8.77 seconds to 0.60 seconds with the Silero veto. This measures a tradeoff on existing narration edits using their verified transcripts. Ship scope should be determined against independently reviewed Russian dialogue, quiet speakers in real stereo and saved narration edits. [Original narration acceptance](PURFFLE_SHORTS_20261211.md)

Two controlled stereo files used the same 1.2-second AMI excerpt, inserted at 1.0 seconds into four seconds of silence. One placed it only in the right channel with a −38 dBFS peak. The other put opposite-polarity copies in both channels with −12 dBFS peaks. FFmpeg detected activity from the original stereo in both cases. Applying `pan=mono|c0=0.5*c0+0.5*c1` before detection classified all four seconds as quiet in both files. This is a reason to run any future acoustic veto on the source channels. The receipt includes fixture hashes and exact detected intervals. [FFmpeg silence detection](https://ffmpeg.org/ffmpeg-filters.html#silencedetect)

## Reproduce

Place the official annotation ZIP and the three pinned headset WAVs in a local directory. Run from Windows with Factory's existing ASR extra, provisioned small model and a local FFmpeg executable. The tool verifies the dataset file hashes before reading them and creates a new output directory for its report and audition audio.

```powershell
python tools/oss-probes/ami_overlap.py --assets data/ami-input --models data/models/asr --ffmpeg tools/ffmpeg/bin/ffmpeg.exe --output data/ami-benchmark
```
