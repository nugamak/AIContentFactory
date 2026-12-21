# Clip-local speech diagnostic · Windows · 2026-12-16

The [offline probe](../../tools/oss-probes/probe_clip_speech.py) answers one question. Does the same detector, started on a saved cut, find possible speech in a long gap missed on the full recording? The output is unverified evidence for listening. Nothing writes to Factory. There is no caption input, global threshold change, new dependency or automatic repair.

## Reproduce

Use the existing pinned ASR environment, a local verified Small model directory and a trusted, immutable ASR_AUDIO and TRANSCRIPT pair from one run. Match the transcript producer's audio ID and SHA-256 to the WAV artifact and take both digests and the SOURCE ranges from that run. The two hashes check bytes, not account ownership or consent. No database or credentials are required. Keep JSON containing speech private.

```powershell
python tools/oss-probes/probe_clip_speech.py $wav $transcript $model --wav-sha256 753767acbfa711c23614933b3383edb523180b2c390e8d5ce7568564b74db2da --transcript-sha256 3d9abfbd3800f0c63881bcd7df77a7932a528a4217d891744853bd6edc40d7e4 --clip 23900000 54240000 --clip 345280000 388960000 --clip 196410000 226310000 --clip 298960000 341460000 --clip 382870000 412090000
```

All ranges are half-open SOURCE microseconds. The probe checks the document, duration and full-source VAD intervals. For up to five cuts of at most 60 s it finds gaps of at least 3 s outside both speech intervals and positive-length word timings. It looks for a complete clip-local detection inside each gap, with padding disabled to exclude neighboring speech padding. Only matching contexts of up to 6, 8 and 10 s are decoded with Factory [transcribe_span](../../factory/backend/asr/faster_whisper_backend.py). This uses the saved language, no VAD, conditioning or prompt. The limit is 12 distinct spans per invocation, in input order. Each check lists zero-based read indices and any omissions. Inspect the raw hypotheses, probabilities and timing conflicts before listening. Repeated outputs share a model and audio.

## Which stage lost the line?

Factory base `3309389bbe60839f8d9259cd0c41040963834062`, [Tears of Steel](https://download.blender.org/demo/movies/ToS/tears_of_steel_720p.mov), © Blender Foundation 2012, [CC BY 3.0 and credits](https://mango.blender.org/about/). No film, captions or model files included. MOV SHA-256 `efa9062d9cdb7a338e40ad530dfdf234806743f29ae6a1a136b97ece4e588e8f`. CPU int8, four threads, [Systran Small](https://huggingface.co/Systran/faster-whisper-small/tree/536b0662742c02347bc0e980a01041f333bce120), faster-whisper 1.2.1, CTranslate2 4.8.3, ONNX Runtime 1.31.0.

1. Preview 5 covers 382.870–412.090 s. Decoding the MOV to 16 kHz mono produced the exact 11,745,489 samples in the prepared WAV. In the 405.30–409.20 s listening window the preview and prepared signal peaked at zero lag (±200 ms search, normalized correlation 0.9969).
2. The last kept interval before the gap ended at 392.912 s. The next started at 410.352 s. A segment bridged this region but adjacent word boundaries were 393.040 and 410.480 s. Of the 276,992 samples in the common gap, **zero** reached the main speech decoder. The full input yielded 110.208 s after VAD. An existing raw decoder trace matched the full PCM, engine versions, VAD intervals and final transcript hash. The omission already existed before normalization. [G12](../../factory/backend/asr/coverage.py) plans repairs inside VAD intervals. It made four attempts elsewhere with budget left.
3. In the gap the original Silero peak was 0.44285 at 408.000 s, below 0.5. Starting at 382.848 s on the same 32 ms grid raised it to 0.74084. Starting at the actual cut gave 0.80267. Starting at 0.022 s instead of zero gave 0.52515. Thus both preceding context and framing matter here. A global 0.4 test admitted 12.480 additional seconds, just 1.024 in this gap. This does not establish that the other additions are speech or errors.

## Result and limits

Of eight qualifying gaps across five cuts, one produced a local trigger (407.894–408.182 s). Four of four triggered reads returned “I'm sorry.” It was absent from the source gap. All four segment records matched the same windows from an earlier ungated test. Total elapsed time for five cuts in one Windows invocation was 33.77 s, including checks and model load.

| Source context (s) | First word (s) | Second word (s) |
| --- | --- | --- |
| 400.352–410.352 | 406.332–407.732 | 407.732–408.112 |
| 401.040–409.040 | 406.520–407.720 | 407.720–408.080 |
| 402.352–410.352 | 406.332–407.732 | 407.732–408.092 |
| 404.352–410.352 | 406.332–407.732 | 407.732–408.092 |

Separate full-cut reads without VAD on the prepared audio and the AAC preview both placed the phrase at clip 23.620–25.220 s. The [network-blocked runtime check](../../tests/asr_real_check.py) on the same PCM cut, with default VAD and automatic language detection, also returned the phrase but placed the first word at 9.600–9.600 s. This is a timing failure. Listen around 22.43–26.33 s. Do not copy these word boundaries into an edit.

At 607–619 and 688–700 s the probe scheduled no reads. Forcing ungated decoding emitted text in 8/12 music reads and 6/6 digital-zero reads. Testing five consecutive 60 s blocks from 420 s triggered two, with six reads and conflicting text. No automatic acceptance. An existing 180 s Russian conversation had no eligible gap, so it cannot establish sensitivity. The operator knew the reported issue. No supplied words, title, subtitles or known line location were used to schedule reads. One film and correlated model outputs cannot establish recall or precision. Keep this an offline diagnostic pending human review and independent labels.
