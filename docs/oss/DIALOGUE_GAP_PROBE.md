# Offline dialogue coverage and cut comparison | 2026-12-15

This is a research utility. No worker, saved edits, defaults, approvals or posting behavior change. It runs locally on existing inputs. There is no dependency on the #262 ingest UI.

## Where the late speech disappeared

Windows source run `01M9TRP3ZG61ZX7NA1AGX1CKCZ` from the #262 lab. ASR, selection and their configuration were unchanged through base `42bf991db589b0e36602a95f548031e894d78fd0`. The temporary film inputs were [Tears of Steel](https://mango.blender.org/production/tears-of-steel-download-watch/), © Blender Foundation 2012, [CC BY 3.0 and credits](https://mango.blender.org/about/), [publisher MOV](https://download.blender.org/demo/movies/ToS/tears_of_steel_720p.mov) and [publisher English captions](https://download.blender.org/demo/movies/ToS/subtitles/TOS-en.srt). Local reframing, excerpts and signal analysis only. Keep the complete credit scroll for showings. No media or transcript content is distributed here.

| Stage | Check on the same input |
| --- | --- |
| Source and S1 audio | Verified source SHA-256 `efa9062d9cdb7a338e40ad530dfdf234806743f29ae6a1a136b97ece4e588e8f`. FFmpeg 9.0.2 decode to mono s16le at 16 kHz equaled the prepared PCM sample by sample. |
| [S1 handler](../../factory/backend/pipeline/transcribe.py) | Artifact IDs and producer digests link prepared WAV → transcript → candidate pool. Both the independently decoded samples and the full array passed to the backend have 11,745,489 samples, 734.0930625 s, float32 SHA-256 `10d45aac3035ec0083645e2c4ba9a5cea57e3f3a0374ef40d8a24898ef4a9266`. |
| [VAD and decoder](../../factory/backend/asr/faster_whisper_backend.py) | Replaying detected intervals exactly matched saved intervals, ending at 423.184 s. The full-array transcribe call enabled VAD and reported 110.208 s after filtering. The first loss of late coverage is here. This does not identify which properties of the soundtrack caused the detector to miss speech. |
| Native engine → sanitizer → [recovery](../../factory/backend/asr/coverage.py) | Native main pass and cleaned output end at 422.720 s. 28 main segments and 244 words. The four recovery calls target gaps within the VAD regions. Final 33 segments, 255 words, identical final byte hash to the old run. The old run did not archive raw decoder responses. These intermediate values are from a traced replay. |
| [Pool](../../factory/backend/selection/pool.py) | Original candidate pool SHA-256 `0413a2143406cc78795d284a88e98dcab0c64b146e7891e56279494185407ee6` reproduced. No ranking of that text could recover unrepresented final dialogue. |

Same [small model](https://huggingface.co/Systran/faster-whisper-small/tree/536b0662742c02347bc0e980a01041f333bce120) at `536b0662742c02347bc0e980a01041f333bce120`, CPU int8, four threads, faster-whisper 1.2.1, CTranslate2 4.8.3, ONNX Runtime 1.31.0. Automatic language detection on the original. No model downloads.

Early controls at 21–33 and 47–57 s had 30 and five main words. At 402–413 the main pass missed an apology in a long gap between words despite one segment spanning the gap. The 418–434 window had four original words. No main words in 490–510, 514–541 or 555–570. Unguarded span recognition also generated the same generic sign-off at 607–619 and 688–700 over the score, plus a word at 732–734.093 and on four seconds of digital zeros. An unrestricted fallback is unsafe. No threshold change.

## Reproduce the comparison

Use the S1 TRANSCRIPT and ASR_AUDIO files for that edition and the local pinned model directory. Run from the repository root with the existing Factory speech environment. Save the following JSON as film-plan.json. Values in windows_us are half-open source intervals in microseconds.

```json
{"transcript_sha256":"3d9abfbd3800f0c63881bcd7df77a7932a528a4217d891744853bd6edc40d7e4",
 "audio_sha256":"753767acbfa711c23614933b3383edb523180b2c390e8d5ce7568564b74db2da",
 "srt_sha256":"ce9578f6fe098a5821045a38884b229160f9e7ba27890448a92f5be330c6e6fe",
 "windows_us":[[402000000,413000000],[418000000,434000000],[490000000,510000000],[514000000,541000000],[555000000,570000000],[607000000,619000000]],
 "topics":[["robot hand"],["broke my heart"],["world's changed"]]}
```

```text
python tools/oss-probes/dialogue_gaps.py film-plan.json transcript.json --audio asr.wav --model SMALL_DIR --srt TOS-en.srt
python tools/oss-probes/dialogue_gaps.py ru-plan.json dialog.transcript.json
python -m pytest -q tests/test_oss_dialogue_gaps.py
```

Only use authorized local files. The probe checks file digests against the operator's plan. Verify that audio, transcript and reference belong to the same edition independently. No online model lookup. Output is a JSON comparison on stdout. An altered plan has a different hash.

For unoccupied cues the probe requires an exact normalized phrase of at least two words from the audio, once in each of two differently padded reads. The same model performs both reads, without caption prompts. The second input starts 1.3 s earlier and ends 0.6 s later where possible. Reject candidates with inconsistent word timing, poor confidence, existing words or occupied VAD spans. Apply additions only to an in-memory copy for the comparison. Original VAD statistics remain those of the baseline. This is not a new production transcript.

* Five supported cues (61, 71, 72, 74, 75), 20 additional tokens, four cues after 423 s. Peak word-edge differences of 80, 40, 40, 0 and 60 ms between the two reads. The original 255 words, times and probabilities were preserved. Cue 70 moved by 1.1 s and was withheld. Cues 65–69, 73 and 76 also withheld. Zero negative-window additions. Absence of reference cues blocks those additions by design. These controls do not establish precision on incorrect subtitles.
* No cue text is copied into the candidate. Lexical agreement can still be wrong. Listen especially at 406–408, 505–508, 518–520, 534–536 and 559–564. A shared error across two reads is possible.

## Selection and second recording

Rebuild Factory's own eligible windows before overlap suppression. A topic group is an editor's ordered list of literal phrases. Prefer a statement ending over a hanging question or a cross-cut reply. Minimize duration plus time to the first match, breaking ties by Factory score and range. No overlap ban, no minimum output count. More than 70% between word timestamps is an advisory inspection flag, not proof of silence. Punctuation and lexical anchors cannot prove a thought is complete. These cutoffs, chosen windows and phrases are exploratory.

| Comparison | Result in source seconds | Assessment |
| --- | --- | --- |
| Default top five | 23.900–54.240, 345.280–388.960, 196.410–226.310, 298.960–341.460, 382.870–412.090 | The second and fifth share 6.09 s. The second stops before the answer. The third lacks context. The fourth repeats the conflict. |
| Default after coverage | Same first two, then 534.210–563.950, 196.410–226.310 and 298.960–341.460 | The new third choice starts at a continuation and skips the setup. The apology leaves the top five. More words alone did not improve the set. |
| Topic comparison on original → augmented | Conflict 23.900–45.264 in both. Hurt 364.490–388.960 (inspect) → 382.870–408.570. Late theme absent → 518.210–563.950 (inspect). | Keep two possible story beats for listening. The first ends before the unrelated line but retains the transition card. The second includes the reply without the crew aside. Check first syllables. Hold the late variant because the long pause and subsequent change of scene undermine standalone clarity. |
| Russian control, same rules without captions | Default 105.120–141.010, 10.870–45.480, 72.550–104.880 and 45.790–76.600. Topic 25.290–74.310. | The story now contains both the caller's setup and a question about AI with its reply, instead of ending at a comma or opening with a detached answer. Still needs listening. |

The Russian input was the first 180 seconds of DataHive [Russian Conversations Sample](https://huggingface.co/datasets/datahiveai/russian-conversations-sample/tree/1d22534f5a9ef4a377bc42faeb456d456ce29850), ru_000015.mp3, [CC BY 4.0](https://huggingface.co/datasets/datahiveai/russian-conversations-sample#license), SHA-256 `04edb9ff4b5ff67cea9a54c0b7a22ca959db0a6230ce74fd7ad23585e55b0d99`. Local 16 kHz mono ASR and stereo listening extracts. Use this ru-plan.json for the saved transcript.

```json
{"transcript_sha256":"2afb1296553dc003da6475ef6fc9b527d7b415f76225969e39ec65bfb0959e44","topics":[["бот звонит","АИ"]]}
```

This checks transfer of topic-guided selection only. No independent Russian reference track was available for validating recovery. The query words and reference windows were chosen after seeing the material. This is not a blinded test or a generalization claim. Keep the existing defaults until a separate listening and labeled evaluation.
