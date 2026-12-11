# Cut edges in long, overlapping dialogue

Factory offered a real clip whose opening falls in a voiced syllable and whose first selected word has zero duration. The same defect was absent in the two earlier LibriVox recordings and the one-minute AMI pilot. This trial extends the earlier [frozen-text qualification](FROZEN_WORD_ALIGNMENT_20261212.md) from word timing to the actual Factory shortlist.

## What ran

We replayed the current Factory CPU transcription, timestamp sanitization, hallucination checks, recovery and selection on six disjoint two-minute excerpts from the three AMI mixed headset recordings. The two sets contain different portions of the same meetings. We used the prepared Faster Whisper Small model, int8 and four CPU threads. Each shortlist policy got the same transcript and source clock. There were 1,289 ASR words and 83.80 s of annotated simultaneous word activity.

The boundary check measures the start and end of each shortlisted clip, after Factory padding. It requires an edge at least 60 ms from both ends of a published word interval. Edges within 500 ms of an excerpt edge are excluded from this count because the source excerpt may already truncate the word. AMI word times come from forced alignment of human transcripts. The criterion is a screening reference with timing and speaker-mix uncertainty. It does not evaluate narrative quality or establish that every flagged cut is audible. The releases are CC BY 4.0. [AMI recordings and annotations](https://groups.inf.ed.ac.uk/ami/download/) · [AMI transcription and timing method](https://groups.inf.ed.ac.uk/ami/corpus/transcription.shtml) · [Numeric receipt](DIALOGUE_CUT_EDGES_RESULTS.json)

## Shortlist comparison

| Policy | First excerpts, clips / reference cuts | Second excerpts, clips / reference cuts |
|---|---:|---:|
| Factory | 9 / 5 | 9 / 12 |
| AutoSubs timestamp module followed by Factory selection | 9 / 5 | 9 / 12 |
| Shadow control requiring a timed word at each endpoint | 9 / 4 | 9 / 12 |

The AutoSubs Rust module from `tmoroney/auto-subs@79e73295193cc04046c6cc13c5418e296d6777fe`, blob `5832399aef59da986afe7803f70034b94994fcca`, ran unmodified through a small Windows-hosted WASI harness. Its public functions assign words to a speech region, clamp leading and trailing overhangs, resolve overlapping words or segments, and translate VAD intervals to the expected offset. The probe passes Factory's existing Silero intervals and word ranges to the exact module. A Rust 1.86.0 cross-build and Node 24.14.1 executed all 14 upstream tests. The MIT notice permits commercial reuse with attribution. This test ran the timing module only and reused Factory weights. AutoSubs' full application, models, optional codecs and assets require their own qualification. [Pinned Rust module](https://raw.githubusercontent.com/tmoroney/auto-subs/79e73295193cc04046c6cc13c5418e296d6777fe/AutoSubs-App/src-tauri/crates/transcription-engine/src/post_process/vad_snap.rs) · [Pinned MIT notice](https://raw.githubusercontent.com/tmoroney/auto-subs/79e73295193cc04046c6cc13c5418e296d6777fe/LICENSE)

AutoSubs changed 28 word ranges by up to 5.558 s. Five passages got at least one different shortlisted range. The number of suspected cuts stayed the same in each passage. Decision **DEFER** for Factory selection.

The separate positive-duration control removes one real unsafe suggestion without reducing the total shortlist size on these inputs. At source time 421.570 s of IS1009a, the waveform shows sustained voicing across the cut, the annotation puts the edge inside a word, and the 60 ms signal levels are −21.8 and −18.8 dBFS. Opening the alternative instead moves the start to 428.350 s, 6.780 s later, while retaining the same end at 453.240 s. That changes the edit's opening and needs editorial review. The control was a temporary replacement of the window enumerator used only for comparison. Existing shortlist and Review artifacts retain their committed ranges.

The local audition includes this clear example and the disputed ES2004a end at 469.450 s. The second sample's signal falls to −58.8 and −61.0 dBFS around the edge. The reference label alone gives weak evidence of an audible cut there. The WAV pairs preserve the exact source samples. We inspected the waveforms and signal levels. A human listening panel did not take place.

## Warning-only acoustic comparison

The existing bundled Silero CPU path was rerun on identical audio with fixed warning-only settings. Nothing was re-transcribed or moved for this comparison. The table counts detected reference cuts and warnings without a matching interior label, in that order.

| Threshold / padding | First set (5 reference cuts, 12 other edges) | Second set (12 reference cuts, 6 other edges) |
|---|---:|---:|
| Factory 0.50 / 400 ms | 4 / 5 | 10 / 3 |
| 0.35 / 400 ms | 5 / 5 | 10 / 4 |
| 0.25 / 400 ms | 5 / 6 | 11 / 4 |
| 0.35 / 80 ms | 4 / 1 | 6 / 0 |

The narrower padding reduced extra warnings but missed half of the reference cuts in the second set. Keep the existing detector configuration. The next narrower product candidate is an explicit Review warning when either selected endpoint has zero measured duration. Validate the warning against previously saved suggestions and manually reviewed Russian dialogue before revising the assembly or selection policy.

## Reproduce

Use the existing Factory ASR environment and model. Prepare the AMI mixed headset WAVs plus `ami_public_manual_1.6.2.zip`. Put the upstream `vad_snap.rs` file from the pinned revision in an isolated build directory under the name `autosubs-vad_snap.rs`. Its Git blob must match the value above. Copy only the tracked `autosubs_harness.rs` beside it. Install a Rust toolchain with the `wasm32-wasip1` target and use Node 24.

```text
rustc --edition 2021 --target wasm32-wasip1 -O BUILD/autosubs_harness.rs -o BUILD/autosubs-module.wasm
rustc --edition 2021 --target wasm32-wasip1 --test BUILD/autosubs_harness.rs -o BUILD/autosubs-tests.wasm
node tools/oss-probes/dialogue-cut-edges/run_autosubs.cjs BUILD/autosubs-tests.wasm EMPTY_FILE BUILD/tests.log --test-threads=1
python tools/oss-probes/dialogue-cut-edges/long_dialogue_edges.py --ami AMI_DIR --ffmpeg FFMPEG --model-store LOCAL_ASR_MODELS --output-dir TRIAL
python tools/oss-probes/dialogue-cut-edges/dialogue_edge_vad.py --ami AMI_DIR --ffmpeg FFMPEG --model-store LOCAL_ASR_MODELS --output-dir TRIAL
python tools/oss-probes/dialogue-cut-edges/compare_autosubs.py --node NODE_EXECUTABLE --wasm BUILD/autosubs-module.wasm --ami AMI_DIR --output-dir TRIAL
```

Repeat the two Python audio commands with `--holdout` before running the final comparison. Use `HF_HUB_OFFLINE=1` for the local audio run. Keep the raw transcripts, media and compiled Rust artifacts in the isolated trial directory. The receipt contains source and PCM digests, configuration and transcript digests, exact bounds and outcome counts.
