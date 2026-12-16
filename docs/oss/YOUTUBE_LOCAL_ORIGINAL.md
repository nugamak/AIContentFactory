# A topic, a public search and a locally supplied original

## Operator path

1. Open Overview → New source → Find a video on YouTube. Enter a public topic and follow the link. Only this click sends the query to YouTube in another tab. Search does not require a YouTube Data API credential in Factory.
2. Paste a result link. The client recognizes a clean watch, Shorts or youtu.be link and strips a single supported YouTube search or share tag. Check for an existing original before uploading. A hit can reopen that account's first run. A miss means only that this account has no declared original under that video ID. Check the publisher and rights independently. Obtain an authorized original from its owner, upload it, declare rights and evidence, then start once.
3. Reopen the local entry under Discovery and follow its run into Review. This is a declared association. No inferred license, scraped metrics, API quota charges or live search results are stored. No download from the supplied URL. The existing Instagram path still accepts post and reel links.
4. An identical upload lets the operator open the first run. A different file tagged with the same YouTube ID in this account is refused with a route back to that account's original run. Repeating an idempotent request returns the original run. Deliberate reprocessing after explicit confirmation of current rights remains available. Different IDs **and** different bytes are outside this check.

The account owns the topic, Discovery event, attestation, artifact and run. Only the canonical source identity is shared. The local profile is archived and has no search job. An already linked original stops a pending authorized mirror acquisition before GET. Finalization checks again in its write transaction. No schema, worker, ranking or ASR change.

## Windows evidence on 2026-12-14 (UTC+05)

Base `60bba75c9ad0dc71c84832592973d04f53eb412c`. Production web build with desktop.serve, supervisor, one CPU worker, existing small English-capable Whisper model, an isolated account and actual MP4s. No packaged binary claim. USD 0.

* At 22:04:01–06 a YouTube-scoped web search for `"Tears of Steel" Blender Foundation open movie full film` returned [Blender's 2012 upload](https://www.youtube.com/watch?v=R6MlUcmOul8) first. The indexed snapshot showed 2,706,973 views and 28,000 likes. The signed-out YouTube search opened from the form at 22:19:51–22:20:03 also showed that upload first, 12:15, about 2.7M views and 14 years old. The wider query `Blender Foundation sci-fi open movies conflicts humans robots short film` at 22:20:29–42 also surfaced shorts and a 4K edition. These are point observations. No measured growth or trend.
* Chosen for the verified channel, [release page with this exact embed](https://mango.blender.org/production/tears-of-steel-download-watch/), dialogue, [rights statement](https://mango.blender.org/about/) and [publisher downloads](https://mango.blender.org/download/). Tears of Steel © Blender Foundation, 2012, mango.blender.org, [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). Keep the complete credit scroll for showing. Original preserved. Local reframed and transcoded excerpts for review only. No media distributed with this PR.
* [720p MOV](https://download.blender.org/demo/movies/ToS/tears_of_steel_720p.mov) from Blender, 372,178,639 bytes, 1280×534, 24 fps. File and stored source SHA-256 `efa9062d9cdb7a338e40ad530dfdf234806743f29ae6a1a136b97ece4e588e8f`. [English reference subtitles](https://download.blender.org/demo/movies/ToS/subtitles/TOS-en.srt) SHA-256 `ce9578f6fe098a5821045a38884b229160f9e7ba27890448a92f5be330c6e6fe`. The separate S1 analysis WAV has SHA-256 `753767acbfa711c23614933b3383edb523180b2c390e8d5ce7568564b74db2da`.
* Discovery `01M9TRP3Z2N56Q2XAX24R61DWZ` → S1 `01M9TRP3ZG61ZX7NA1AGX1CKCZ`. Ten automatic jobs from prepare through quality in 354.860 s, one attempt each. Five previews opened. A separate Review action saved cut 1 as v2 and rendered one 1080×1920 MP4. Download matched artifact `01M9TSK0XJ3G67YG390YBJ7H5S`. Both versions retained. Database totals after both duplicate probes and the edit were one source, one event, one pipeline run, five items, eleven jobs, zero decisions and zero publication attempts.
* Re-uploading the MOV reopened the same run. A stream-copy MP4 with equal per-stream hashes but file SHA-256 `6abc1d49a702b87870810f60b495744042cd2a7e0adbc77c98edb6ad68b6eaef` and a short link returned HTTP 409 YOUTUBE_ORIGINAL_LINKED. The initial test rejected at commit, leaving an unowned placement. A follow-up preflight rejects known IDs before placement. See the regression assertion in tests/test_youtube_original.py. The transaction guard remains authoritative for races.

## Editorial assessment, separate from render success

Source time in seconds, half-open. Based on reference cues, seven frame samples per cut and a second local read of source windows and previews with VAD disabled. These are editorial judgments and listening targets. No human listening or acceptance is claimed.

| Rank | Interval | Standalone value and boundary assessment |
| --- | --- | --- |
| 1 | 23.900–54.240 | The relationship conflict resolves, then a different scene starts. The opening may catch the end of the first insult. V2 ends at 45.264, removing the next spoken line but retaining the time-jump title card visible behind the end of the dialogue. Check the left edge in both. |
| 2 | 345.280–388.960 | Rehearsal and confrontation run together. The cut may catch the start of the reply. Reject as a self-contained cut. |
| 3 | 196.410–226.310 | Countdown is clear, stakes are missing. Cue 25 crosses the end but the second speech pass places the name just before it. Listen before deciding. |
| 4 | 298.960–341.460 | Restates the earlier scene with long holds and a new countdown. Weak without context. |
| 5 | 382.870–412.090 | Strongest automatic exchange from hurt to apology, followed by a crew aside. Check the first syllable. Overlaps 2 by 6.090 s. Keep at most one. |

For each preview and v2, correlate decoded 16 kHz mono with the MOV at the planned in point, center and end using 500 ms windows and ±80 ms search. All 18 peak at 0 samples, minimum Pearson r 0.986481. This measures timing within cuts. It cannot certify that each cut includes the entire intended word.

The last default VAD interval ends at 423.184 s. A second read finds dialogue around 519, 535 and 559–566 s. Only 51 of 76 reference cues intersect default VAD by ≥80 ms. Thresholds 0.35 and 0.25 hit 56 and 57 but still miss the exchange around 519–535. Cue counts are not lost-word counts. No threshold change. Check these windows by ear before changing selection.

A read-only rebuild of the stored pool from the same transcript reproduced all five ranges. The shared span of 2 and 5 is 208 per mille of the shorter clip after integer truncation. With only `pool.max_shared_permille` changed in memory, 207 still shared 6.09 s because a longer fifth candidate survived. At 100 there was no overlap, but the fifth pick became 117.500–138.070, losing the apology. Keep the existing default. These trials test selection only.

## Checking a result before upload on Windows, 2026-12-16

The public [query](https://www.youtube.com/results?search_query=Blender%20open%20movie%20science%20fiction%20robots%20relationships) opened from Overview in a signed-out Chrome profile at 15:35:07–15:35:24 UTC. Twelve visible result cards were recorded locally. These are positions in that observation, with rounded view and age labels. No view velocity or trend was established.

| Position | Candidate | Views, age | Selection evidence |
|---|---|---|---|
| 1 | [Charge rescore](https://www.youtube.com/watch?v=mUFldGHWPeI) | 83, 1 year | A short rescore, no original for this edition |
| 2 | [Blender release](https://www.youtube.com/watch?v=R6MlUcmOul8) | 2.7M, 14 years | Human and robot conflict, dialogue, publisher file and attribution available |
| 3 | [Planet Unknown](https://www.youtube.com/watch?v=nTpR1QayngU) | 5.8M, 8 years | Higher view count, no verified local original for this test |
| 4 | [CHARGE](https://www.youtube.com/watch?v=UXqq0ZvbOnk) | 2.5M, 4 years | Relevant robot conflict, no authorized file staged here |

Use the [publisher release](https://download.blender.org/demo/movies/ToS/tears_of_steel_720p.mov) of Tears of Steel, © Blender Foundation 2012, [CC BY 3.0 and credits](https://mango.blender.org/about/). The full original was retained locally from December 14. Its 372,178,639 bytes hashed to `efa9062d9cdb7a338e40ad530dfdf234806743f29ae6a1a136b97ece4e588e8f`. Local vertical excerpts only. No download from YouTube, redistribution, licensing inference or automatic proof that two editions are identical.

On `a34ae750976d0a2f4abe1b2c3a31c4c411c0b7ae` the copied result had 131 characters including `pp`. The form allowed 120 characters and required upload before reference entry. With the clean URL, desktop services and one CPU supervisor slot completed run `01M9ZQYAVV87EE8201XJ5Z08DP` in 379.894 s from prepare start to QA finish. Ten jobs ran once each. The model was the installed Small revision `536b0662742c02347bc0e980a01041f333bce120`. No manual worker step or SRT input.

After restarting with this change, paste the **copied** result, check the account and show the original run. The two account reads returned the same run in 3.067 s in one observation. Zero new upload bytes or jobs. Chrome played all five 720×1280 previews. The five edit ranges and preview IDs were unchanged. The same 500 ms correlation method above peaked at zero samples in 15/15 windows, minimum r 0.986481. Mechanical playback and signal alignment cannot certify spoken boundaries.

The advisory lookup sends only the 11-character ID. Unknown suffixes and additional IDs fail closed. Finalization still checks the clean URL and file, including the transactional recheck after an earlier miss. The browser test covers a stale miss followed by a conflict. The API test covers a different account and validates read-only behavior.

In a second isolated database with this change, the raw result produced a miss before upload. A single upload and start with rights evidence stored only the clean watch URL and original topic. Discovery reopened `01M9ZRKYFEX52G8RDVMRR7145R`. All ten jobs ran once, 305.292 s from prepare to QA. Timing varies with worker load and fan-in. This is not a processing speed claim. Rechecking the same pasted result reached the link in 3.044 s with no upload. The database still contained one source, one run, five NEW items and zero decisions, submissions or publication attempts. All five preview hashes, ranges and 15 offsets matched the baseline. Local SHA-256 receipts:

- Queue history `03c49e16ebd9d60e53b73013d16bb6cca38a7c29bd1b3b938a7de01f4e79ea8f`
- Source, artifact and audio measurements `afcf3930ba8075c9285cde17ab6abd0538b653c2fcd34d3e2bb41081b4bafb7c`
- Read-only replay and playback `e1a864bcb6d992d37a0e2525ec3c5d460228d8afb8f40fbcad1969d03f2d8148`

## Focused regression checks

Run `pytest -q tests/test_youtube_original.py tests/test_instagram_original.py tests/test_discovery_original.py tests/test_pipeline_ingest.py` and the existing web build and `e2e/ingest.spec.ts`. The browser fixtures check the form contract without contacting YouTube. The public search and the local desktop run above were separate live checks. No external accounts, paid inference, new weights or publishing.
