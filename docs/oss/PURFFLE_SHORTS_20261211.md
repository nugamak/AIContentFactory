# Long recordings to vertical shorts

The [pinned purffle-shorts source](https://github.com/Chamanrajragu/purffle-shorts/tree/a9a82460ab2f2612f94b15cc9e3badc44b2233e8) is GitHub repository 1268078784. The code is MIT. The adaptation retains [Purffle's original copyright and permission notice](../../factory/backend/review/Purffle-MIT.txt). The selected component needs Python and Factory's existing FFmpeg pair. No API key, new model, GPU or upstream demo assets are needed for the adaptation. The upstream optional face model, downloads and hosted inference have separate terms and were outside the adoption scope.

| Purffle source | Current Factory baseline | Decision |
|---|---|---|
| [`sentences`, `transcript_block`, `pick_clips`](https://github.com/Chamanrajragu/purffle-shorts/blob/a9a82460ab2f2612f94b15cc9e3badc44b2233e8/purffle_shorts/clipper.py#L141-L250) | S1 selects multiple independently scored ranges across the complete pinned word transcript and submits vertical suggestion previews to its existing queue. The earlier real-word boundary trial found all 30 shortlisted boundaries outside timed words on three recordings. | Keep Factory select/rank. Purffle's LLM prompt stops after 60,000 characters, while its offline fallback spans the transcript. A bounded upstream prompt test excluded a unique late sentence. |
| [`keep_ranges`, `retime`, `select_expr`, `audio_cut`](https://github.com/Chamanrajragu/purffle-shorts/blob/a9a82460ab2f2612f94b15cc9e3badc44b2233e8/purffle_shorts/clipper.py#L381-L461) | Review saves a continuous source range and derives caption times from its start. The earlier measured gap logic protected the outer clip boundaries. | **ADAPT** internal pause shortening, shared A/V boundaries and caption retiming. Keep transcript word IDs and use Factory's existing Review render, QA and approvals. |
| [`face_samples`, `plan_face_crop`, `crop_filter`, `render_clip`](https://github.com/Chamanrajragu/purffle-shorts/blob/a9a82460ab2f2612f94b15cc9e3badc44b2233e8/purffle_shorts/clipper.py#L292-L374) | Existing center, fit/blur and OpenShorts-derived general-shot framing already output 9:16. Factory can burn captions or export SRT. | Reuse the current framing and caption paths. Face geometry lacks speaker identity. Leave active-speaker qualification to a separately verified audio-visual component. |

Gitingest 0.3.1 prepared ten local files at the supplied SHA. The receipt gives exact filters, path and blob IDs. Unmodified upstream function bodies were executed in isolation against 40-second windows from each of the same Russian and English recordings. Purffle kept 38.20 and 36.63 seconds, respectively, and built explicit mono audio filters. Factory's protected internal cuts kept 38.77 and 37.03 seconds. Factory treats timed fillers as speech. Both implementations kept every selected word in these windows, as measured against the saved ASR timestamps.

## Factory change

Upload an authorized long video and start S1 from the account overview. Open the completed run in Review. On any suggestion, enable **Shorten long pauses**, optionally enable captions, save a new edit version and render its current master. Review displays the resulting duration, and seeking by word uses the master timeline when it is loaded. Each candidate from the run has its own edit, job, artifact and decision.

The frozen pause recipe uses inward rounding on Factory's 30-fps clock. It shortens internal gaps over 0.6 seconds with 0.15 seconds of speech padding on each side. Every timed word, overlapping word interval and reported uncovered speech span is protected. The same cut points choose video frames and corresponding 48 kHz audio samples. The regular render path retains stereo at the output, and plain ASS, SRT and OpenEdit word times share the same retimed clock. Factory still checks the exact source and transcript hashes, binds the paused recipe to the artifact identity and requires each rendered edit to pass its own QA and Review.

## Recording provenance

The Russian recording is Anton Chekhov's «Радость», read by Виталий. The English recording is Chekhov's *A Story Without a Title*, read by Alan Davis Drake. LibriVox identifies these recordings as public domain in the United States. The verification media combines these recordings with an original landscape test pattern and an intentionally asymmetric stereo mix to detect a mono collapse. The raw recordings, generated media and verbatim caption files stay in the local trial directory. [Russian source](https://librivox.org/multilingual-short-works-collection-037-poetry-prose-by-various/) · [English recording](https://librivox.org/short-story-collection-022-by-various/) · [English file](https://en.wikisource.org/wiki/File:Shortstory022_storywithoutatitle_add.ogg)

## Windows end-to-end evidence

The 254-second Russian and 240-second English inputs were uploaded through the existing account overview. Factory ran its pinned local `CPU_SMALL_INT8` ASR, selection, vertical preview render and technical checks. Each run opened five suggestions in Review. Two suggestions per language received an immutable pause edit and burned-in captions. All four 1080 × 1920 masters played in Edge and their corresponding SRT downloads used the compacted timeline.

| Clip | Source interval | Planned output | Pause cuts |
|---|---:|---:|---:|
| Russian 1 | 41.340 s | 39.907 s | 3 |
| Russian 2 | 32.670 s | 31.370 s | 3 |
| English 1 | 31.720 s | 29.353 s | 3 |
| English 2 | 45.960 s | 42.293 s | 6 |

Across the four masters, independent decoded audio correlations and luma comparisons found a lag of zero audio samples and zero frames at all 15 sampled joins. The first control run had a consistent one-frame video offset. Starting the CFR grid at zero corrected it. The audio and video streams' measured end durations differed by at most 63.3 ms and passed the existing Factory duration and A/V QA gates. Both stereo channels survived encoding. The output right-to-left RMS ratio was 0.3604–0.3607 for the intentionally asymmetric input ratio of 0.36. The [machine-readable receipt](PURFFLE_SHORTS_20261211.json) gives the measurements, artifact hashes and restart evidence.

Two real-recording browser tests, three new regression tests and 96 existing Review/safety/caption tests passed locally. One optional live OpenEdit engine test was skipped because its manifest was absent. Its retimed subtitle function was exercised by the new bilingual unit tests. The built Python wheel contained the original MIT notice.

The restart control opened a new edit of the first Russian clip with general-shot framing. Its real CPU process completed FFmpeg, QA and the artifact commit, then exited before acknowledging the queue lease. Recovery reclaimed the same job. A fresh worker completed attempt 2 by reusing the existing master and SHA-256 `6524b650b774f5f2227bccfbb1cd2ca98cfd95b6e2a9c8bf1435b9073d4635d4`. The two stages ran against the same scratch SQLite database and storage directory.

To repeat the browser verification against an isolated live Factory with FFmpeg and the pinned CPU ASR, set `SHORTS_SOURCE_RU`, `SHORTS_SOURCE_EN`, `SHORTS_EVIDENCE_DIR` and `BASE_URL`. From `frontend`, run `npx playwright test -c playwright.review.config.ts shorts-from-recordings.spec.ts`. On Windows, `CHROMIUM_PATH` can select an installed Edge. To render again from the same saved suggestions, set `SHORTS_RESUME_RU` and `SHORTS_RESUME_EN` to the recorded run IDs.
