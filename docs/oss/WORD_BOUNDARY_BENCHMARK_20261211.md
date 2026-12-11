# Word-boundary protection in automatic selection

## Recordings and provenance

The trial ran Factory `c1dcbf06100aa6ea848f0f4182738c753c291825` on Windows with the current `s1.select/1` and `s1.rank` code and the stock selection configuration. It reused the authorized English screen recording and its original frozen transcript from the OpenShorts Review trial. The stored pool requested no scenes. The baseline uses the same scene-free input and reproduces the saved pool byte for byte.

Two independent human recordings came from LibriVox. The Russian sample is Anton Chekhov's «Радость», read by Виталий in Multilingual Short Works 037. The English sample is Chekhov's *A Story Without a Title*, read by Alan Davis Drake and obtained from the Wikimedia Commons copy. LibriVox lists the recordings as public domain in the United States. The test stores media, derived transcripts and playback locally and publishes hashes and timing evidence. [Licensed Factory fixture](OPENSHORTS_REVIEW.md) · [Russian recording and reader](https://librivox.org/multilingual-short-works-collection-037-poetry-prose-by-various/) · [English reader](https://librivox.org/short-story-collection-022-by-various/) · [English source file](https://en.wikisource.org/wiki/File:Shortstory022_storywithoutatitle_add.ogg)

The two new recordings went through Factory's installed CPU_SMALL_INT8 faster-whisper backend, word timestamp conversion, Silero speech intervals, sanitisation, hallucination and recovery paths. The verified model was `Systran/faster-whisper-small@536b0662742c02347bc0e980a01041f333bce120`, with model file SHA-256 `3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671`. All comparison modes for each recording consume the same frozen transcript. Word timing is measured against that transcript and VAD uses its saved speech intervals. Human word-boundary annotation and editorial ranking quality are outside this trial. [Factory ASR](../../factory/backend/pipeline/transcribe.py) · [Pinned model terms](https://huggingface.co/Systran/faster-whisper-small/tree/536b0662742c02347bc0e980a01041f333bce120)

## Comparison method

The baseline calls the existing `build_pool` and `rank_pool` and asks for the first five picks. Factory already starts from gaps between words and uses half-gap padding up to its configured caps. The trial compares baseline selection, strict zero-margin protection and 100 ms and 250 ms margins on both sides of each interior cut. The safe interval uses the latest end of any earlier word and the next word's start. For each eligible window the guard preserves the selected word indices and moves a cut only as far as necessary within the same gap. The clip still has to meet the 20–60 second duration range and uncovered-speech rules. If the gap cannot hold both margins, the window is excluded before Factory scores it and applies the same overlap and ranking rules. [Existing boundary rules](../../factory/backend/selection/boundaries.py) · [Windows and exclusions](../../factory/backend/selection/windows.py) · [Pool and rank](../../factory/backend/selection/pool.py)

The receipt counts crossings of timed words separately from cuts inside a VAD speech span. A VAD span can contain gaps between words, so the two measures answer different questions. Source start and end are treated as physical media edges. Each configuration ran three times in alternating order and returned byte-stable pool output on repeated execution.

## Runtime results and decision

| Recording | Timed words | Stock windows | 100 ms windows | 250 ms windows | Same top-five source ranges at 250 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Licensed screen recording, 59:56.469 | 10,257 | 454 | 454 | 329 | 5 / 5 |
| «Радость», 4:14.068 | 490 | 492 | 492 | 219 | 5 / 5 |
| *A Story Without a Title*, 12:20.834 | 1,680 | 1,313 | 1,313 | 1,313 | 5 / 5 |
| Total | 12,427 | 2,259 | 2,259 | 1,861 | 15 / 15 |

All 30 cut points from the stock shortlist stayed outside the timed words. The closest interior cut to a timed word was 290 ms away. Both the exact and 100 ms guards preserved every stock candidate on these inputs. The 250 ms guard removed 398 eligible windows (17.6%) and replaced one lower-ranked option in the licensed recording's pool. The ranked top five on each recording kept their word indices, exact times and order. The three pairs of first-ranked excerpts rendered through FFmpeg had identical PCM hashes. The output samples also matched the corresponding slices of the prepared source PCM. Median pool-and-rank times across recordings were 106–249 ms for baseline and 47–254 ms with the 250 ms guard. Those figures include scoring the remaining windows. [Checksums, clip coordinates, per-mode counts and measurements](WORD_BOUNDARY_BENCHMARK_20261211.json)

Twenty-one of the 30 cuts were inside a broad VAD span in every mode. They were still outside timed words. These transcripts contained no adjacent overlapping word timings. Keep the existing auto-selection and defer a new hard buffer. A stronger reason to reopen is a verified audible cutoff with independent annotations, including rapid or overlapping speech and an inaccurate ASR edge. A guard informed by the same transcript cannot establish that its word boundaries are acoustically correct.

Evidence level is `RUNTIME_TESTED` for the isolated alternative with real source media and PCM playback. `INTEGRATED` is the current Factory picker. The next comparison can use the existing selector and add independent labels around actual failed cuts.

Windows local validation passed 370 existing tests covering boundaries, windows, views, deterministic pools, ranking, parity and the Select/Rank pipeline. The trial uses the unchanged Factory code for those stages. The six local WAV outputs were verified against the source at the exact 16 kHz sample indices in the receipt.
