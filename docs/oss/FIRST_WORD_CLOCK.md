# When an ASR word lands on the wrong side of a pause

[Offline probe](../../tools/oss-probes/check_first_word_clock.py) · [tests](../../tests/test_first_word_clock_probe.py) · [Factory ASR](../../factory/backend/asr/faster_whisper_backend.py) · [faster-whisper timing](https://github.com/SYSTRAN/faster-whisper/blob/65882eee9f5cdbeeb2d877f1131d48cf241b327d/faster_whisper/transcribe.py)

## Reproduce

Use the existing pinned Windows ASR environment, a local prepared mono 16 kHz PCM16 WAV and its known artifact digest. Times below are integer microseconds in the input WAV. The example uses only the 29.220 s excerpt of clip 5.

```powershell
python tools/oss-probes/check_first_word_clock.py input-clip5.wav $SmallDirectory --clip 0 29220000 --sha256 7ef5a06a504eec3daf821893b0d30efbdee98af46f8a069755e9c555a6201890
python -m pytest -q tests/test_first_word_clock_probe.py
```

- Validate the WAV and existing Small files. Supply one cut up to 30 s. The tool reads the WAV into memory. Use bounded inputs. Sample extraction rounds outward to 16 kHz. Add `clip_origin_us` to **clip-relative** output to locate a time in the provided WAV.
- Compare the default VAD decode to a single continuous Factory span with the same samples, language and thresholds. The latter disables previous-text conditioning. Pass `--language en` or `--language ru` for the corpus cases below. Clip 5 uses automatic detection.
- On raw words, look for a unique adjacent lexical pair on each pass. The first duration must collapse or a word edge must cross a VAD break. Require first onsets to differ by over 600 ms, the second intervals to overlap and their ends to agree within 600 ms. For nonadjacent blocks the alternative must intersect intervening speech. These are exploratory filters.
- Output is local JSON with both timings. It may contain words from the source. Keep private recordings and their outputs local. A cue asks for listening. An empty list does not certify timing. There is no queue, transcript write, Review action or change to editing defaults.

## Why clip 5 fails

[Blender Foundation, Tears of Steel (2012)](https://mango.blender.org/about/) · [source](https://download.blender.org/demo/movies/ToS/tears_of_steel_720p.mov) · [prior source gap experiment](https://github.com/nugamak/AIContentFactory/pull/275). Source 382.870–412.090 s. The original source VAD missed the dialogue. A **separate** timing failure appears after clip-local VAD recovers the words.

1. Before punctuation or Factory cleanup, the CTranslate2 alignment path assigns token positions 17, 18 and the start of 19 to frame 356 (20 ms per frame). The first word is 7.12–7.12 s and the next 7.12–8.26 s on joined speech.
2. Their midpoints straddle the join at 7.616 s. Mapping each midpoint to a retained block restores 14.528 s of discarded time (10.096–24.624 s) only for the second word. The first lands at 9.60–9.60 s and the second at 24.13–25.27 s. [Sanitisation](../../factory/backend/asr/words.py) extends the first to 9.66 s without relocating it.
3. The continuous read gives 23.62–24.42 s for the first word. Extending only the block after the largest break by 400, 800 and 1,200 ms gives starts of 24.49, 24.11 and 23.97 s. None is a human reference. Do not shift the track.

## Transfer checks

Windows CPU int8, four threads, Small `536b0662742c02347bc0e980a01041f333bce120`, faster-whisper 1.2.1, CTranslate2 4.8.3, ONNX Runtime 1.31.0, [config](../../configs/asr.toml) on `6cb624c973cdb34d29491c1fc0daf4b4d489928f`. No captions, word hints or reference times entered decoding. Score afterwards against [AMI Mix-Headset and word labels 1.6.2](https://groups.inf.ed.ac.uk/ami/download/) (CC BY 4.0). [DataHive Russian calls](https://huggingface.co/datasets/datahiveai/russian-conversations-sample/tree/1d22534f5a9ef4a377bc42faeb456d456ce29850) have no independent alignment in this study. Keep audio and transcripts out of Git.

A 400 ms pre-roll failed a separate 11-window challenge. Only three first tokens were eligible for unique reference matching and just one matched across all arms. TS3003a at 1056.90 s was +110 ms by default and −6400 ms with extra context. Do not generalize padding from the film.

For a separate stress set, use the largest internal VAD breaks on a fixed 30 s grid excluding prior windows. These are new intervals in the same seven recordings. Compare two cuts per AMI recording and one per call. Each row gives the start of a 30 s cut and **signed** first-onset errors against a unique adjacent same-speaker label pair. Multiple errors in a cell denote distinct pairs in order.

| Recording | Start (s) | Cues | VAD error (ms) | Continuous error (ms) |
| --- | ---: | ---: | ---: | ---: |
| IS1009a | 330 | 2 | −1390, −10040 | −330, −250 |
| IS1009a | 750 | 0 | — | — |
| TS3003a | 660 | 1 | −23060 | +120 |
| TS3003a | 780 | 1 | −21710 | −200 |
| ES2004a | 390 | 0 | — | — |
| ES2004a | 540 | 1 | −1850 | −430 |
| ru_000002 | 60 | 1 | unscored | unscored |
| ru_000004, ru_000005, ru_000014 | 180, 90, 90 | 0 | — | — |

The five labelled cues had median absolute start error 10.04 s vs 0.25 s. A post-hoc check over 88 uniquely matched baseline pairs found ten errors over 1 s. The rule caught five. Among the five misses, the exploratory continuous read also missed by over 1 s four times and lacked a unique pair once. Lexical alignment, overlapping speakers and reference boundaries can all be imperfect.

The Factory backend and the exploratory run identified the same six pairs. Exact times agreed on nine of ten cuts including empty cases. The Russian alternative started at 89.36 s with previous-text conditioning off vs 88.88 s on. An on/off/on replay of the same continuous samples reproduced this 480 ms change. The choice needs listening. No automatic word insertion or timing correction is justified.

## When the second word also needs a listen

The second word can have a stable end while its start lands in a discarded interval. The offline probe now annotates an **existing** cue with optional `second_word_check` when the VAD start leads its midpoint's retained block by strictly more than 1 s and the continuous onset lies inside that or a later retained block. The original overlap and end checks still apply. Blocks are zero-based and half-open. `lead_us` measures distance to the block start, never a correction amount. Keep both word clocks and one listening action. No new decoder call.

**Windows reproduction.** Use the [AMI TS3003a Mix-Headset](https://groups.inf.ed.ac.uk/ami/download/) (CC BY 4.0, SHA-256 `b6ce59ff735c234afdd94b13744aa26f6785af746170543fd03b33160e920a6d`). Extract samples [10560000, 11040000) at 16 kHz, mono signed PCM16. The digest below is for that excerpt with a standard Python wave header.

```powershell
python tools/oss-probes/check_first_word_clock.py TS3003a-660-690.wav $SmallDirectory --clip 0 30000000 --language en --sha256 75e9e3ef5fa5fbc1477557e661b638b3815703be27874960bead13aee14019f9
```

The pair in TS3003a at 660 s gives one cue. Its second word spans 22.86–25.78 s in the VAD read. Its midpoint falls in [24.240, 25.232), so the start leads by 1.38 s. The continuous read starts at 25.48 s in the next block [25.456, 26.864). The AMI onset is 685.77 s on the source clock. Requiring the very same block missed this case. Neither estimate is an accepted edit.

| Cut origin (s) | VAD onset error (ms) | Continuous error (ms) | Second word marked |
| ---: | ---: | ---: | --- |
| 658 | −2890 | −760 | yes |
| 659 | −270 | −650 | no |
| 660 | −2910 | −290 | yes |
| 661 | −800 | −270 | no |
| 662 | −530 | −310 | no |

These are five views of one event. Replaying 52 captures against [#278](https://github.com/nugamak/AIContentFactory/pull/278) preserved all 12 original cues, including both clocks. The two positive views above were the only annotations added. The replay comprises 10 development cuts, 12 further AMI cuts, 4 shifted cuts and 26 earlier stress variants.

**Comparison.** Count word starts over 1 s from the aligned AMI reference using the same unique same-speaker pair screen as above. Count all other scored positions as controls. A second-word mark can identify another onset without adding another cue.

| Selection | Original | With second-word check | Additional marks on controls |
| --- | ---: | ---: | ---: |
| Six development AMI cuts | 5/10 | 6/10 | 0/78 |
| Twelve further cuts | 1/10 | 1/10 | 0/494 |

The second selection uses 30 s cuts at IS1009a 90/120/390/630, TS3003a 600/1020/1260/1290 and ES2004a 450/480/750/990 s, split evenly between large pauses and dense speech. It contains no new positive for this annotation. The meetings are shared. [AMI timing](https://groups.inf.ed.ac.uk/ami/corpus/transcription.shtml) is aligned to human transcripts. Repeated words and mixed speakers can confound the correspondence.

Of the four other original misses, one can match a repeated token from another speaker, one includes three consecutive repetitions, one follows an omitted hesitation and one overlaps a restart and another speaker. Their exact boundaries still require listening. A separate experimental read starting 1 s later recovered extra words, but also reconstructed partially removed speech. A duration-only alarm added nine non-target marks in the 494 controls. Neither experiment changes the CLI or Factory.
