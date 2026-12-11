# Silero pause veto on saved Review versions

The [Russian stereo benchmark](RU_DIALOGUE_STEREO_20261211.md) identified two questions for Review. The first is whether its largest residual consists of speech or unrelated low-level activity. The second is what a veto does to completed dialogue and narration edits after Factory freezes their transcript, source range, captions and master identity.

## Manual examination of disputed boundaries

The check used the original stereo source and six manually inspected two-channel spectrograms. Each panel spans 600 ms before and after the marked boundary, 80–4,200 Hz. Left is above right. Original-channel decoding and a separate-channel ASR pass supplied additional evidence. The review was visual and numerical. Listening sound quality and word identification still require an auditory check.

| Original call window | Window time | Observation |
|---|---:|---|
| `ru_000002`, starting at 90 s | 6.25–6.39 s | Harmonic activity is visible on both channels around the handoff. Separate-channel ASR timed different tokens in this overlap. |
| `ru_000002`, starting at 90 s | 17.90 s | A short left-channel event begins after the mono cut edge. Left RMS rises from −62.64 to −40.91 dBFS across the two 600 ms bins. Separate ASR attributed a word here, but the spectrogram only supports a localized event and the exact word boundary is uncertain. |
| `ru_000004`, starting at 180 s | 7.067 s and 16.067 s | The first edge borders a broadband burst and low-level activity. The paired edge is on a quiet part of the left channel with the right at digital silence. |
| `ru_000004`, starting at 180 s | 17.733 s and 26.200 s | The right channel is silent through the removed span. A sustained band in the left channel crosses the latter edge. Its content needs a listening judgment. |

Within the two residual cuts, 11.58 s of complete 20 ms frames were flagged active only on the left. Of those, 5.16 s were below −65 dBFS RMS in the original left channel. The gain reduction used in the stereo benchmark was applied after that measurement. The previously reported 11.60 s includes partial-frame intersections. These data describe the detector's labels and signal levels. [Original recording provenance](RU_DIALOGUE_STEREO_20261211.md#source-and-method)

## Saved-version replay

The [probe](../../tools/oss-probes/saved_review_silero.py) operates on a disposable copy of the test factory. The dialogue comes from overlapping speech on two DataHive calls, with the original stereo audio and a deliberately attenuated left channel. The S1 source wraps the audio in a generated test pattern. The narration comes from the earlier Russian and English LibriVox recordings and reuses their original saved Review masters and transcripts. [Narration collection and original versions](PURFFLE_SHORTS_20261211.md#windows-end-to-end-evidence)

The trial saves an immutable baseline, a continuous-range version and a protected version through the existing Review API. During guarded save and rendering, a probe-scoped override derives the same plan from the exact bound transcript and range at both points. Dialogue uses mono Silero plus independent passes on each source channel. Narration deliberately runs the mono veto as a control for what happens if the policy is applied globally. The normal worker claims the normal approval-render job. The override is only active in the research process.

The probe compares subtitle text and timelines, checks technical QA and measured A/V stream lengths, and verifies HTTP byte-range retrieval and stored hashes for both versions. It approves each dialogue baseline in the scratch account only, then verifies that its recorded decision is kept in history and the current protected version has no inherited decision.

The two dialogue ranges deliberately include the disputed source times. The interruption edit uses 51.980–86.570 s of the derived 90-second upload. The current master lasts 13.723 s, the mono-only projection lasts 17.857 s and the per-channel protected master lasts 23.123 s. The last kept interval includes all of the disputed 560 ms left-channel event. The overlap around the speaker transition was already kept by both masters.

The residual edit uses 56.190–89.100 s. Its current master lasts 4.410 s, the mono-only projection lasts 7.243 s and the per-channel protected master lasts 7.343 s. In the 80 ms before the disputed 26.200 s boundary of the original window, the guarded master still removes 70 ms. That edge remains a listening case even though the protected cut is longer.

| Saved edit | Source range duration | Current master | Protected master | Protection used for render |
|---|---:|---:|---:|---|
| Russian dialogue with interruption | 34.590 s | 13.723 s | 23.123 s | Mono plus source channels |
| Russian dialogue residual | 32.910 s | 4.410 s | 7.343 s | Mono plus source channels |
| Russian narration 1 | 41.340 s | 39.907 s | 41.340 s | Mono control |
| Russian narration 2 | 32.670 s | 31.370 s | 32.670 s | Mono control |
| English narration 1 | 31.720 s | 29.353 s | 31.720 s | Mono control |
| English narration 2 | 45.960 s | 42.293 s | 45.360 s | Mono control |

Across the four narration versions, the current planner removes 8.767 s and the forced mono veto removes 0.600 s. The first Russian narrator's current scratch version depended on an external OpenEdit runtime that was unavailable. The trial restored the archived plain-caption edit through the normal Review API and verified its source range, word indices, captions, and pause summary before replaying it.

All twelve masters passed technical QA. Their measured audio and video stream durations differ by at most 63.333 ms. Across the 37 joins, 31 nearby voiced or otherwise distinct signal probes passed a 0.80 normalized correlation threshold against their expected original-channel position. Each of those probes matched at zero-sample offset. The others have insufficient correlation for a timing conclusion, often because the kept material next to a cut has very low energy. Headless Edge opened all six protected masters in the ordinary Review screen, started decoding and reached end of media after seeking near the end. The previous masters remained available by the original ETag, and the two attempts to approve the protected version using a previous dialogue master returned `RENDER_MISMATCH`. [Version, render, join and playback receipts](SILERO_SAVED_REVIEW_20261211.json)

**Decision — TEST_FIRST.** Keep a dialogue-specific control as the candidate policy. Resolve the residual tonal edge with listening evidence before enabling it, and treat narration as a separate regression control. The trial probe is suitable for testing the policy on saved versions. A product version would need a versioned pause recipe so the standard worker could reproduce it after restart from the stored inputs.

## Reproduce

Use the restored test Factory data and the pinned FFmpeg pair. For the dialogue inputs, concatenate the three adjacent quieter 30-second source files for each call from the preceding probe. Use offsets 30, 60 and 90 seconds for `ru_000002` and 120, 150 and 180 seconds for `ru_000004`. Encode original 48 kHz stereo over a 30 fps test pattern, run S1 in the test account and open its candidates in Review. Copy the original narration versions and media into the same disposable database. Use a JSON list of cases with `label`, `kind` (`dialogue` or `narration`), `item` and an optional `word_range` pair for the deliberately selected dialogue ranges.

```powershell
python tools/oss-probes/saved_review_silero.py --data data/review-silero-factory --cases data/review-silero-cases.json --ffmpeg tools/ffmpeg/bin/ffmpeg.exe --ffprobe tools/ffmpeg/bin/ffprobe.exe --output data/review-silero-results
```
