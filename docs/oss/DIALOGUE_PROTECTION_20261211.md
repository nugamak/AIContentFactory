# Versioned dialogue protection in Review

Select **Shorten long pauses** and **Protect dialogue speech** for a dialogue edit, then save a new version. Review history shows which edits use the setting. The default pause option remains suitable for narration. [Saved dialogue and narration trial](SILERO_SAVED_REVIEW_20261211.md)

The `factory.dialogue-pause-cuts/1` recipe narrows the ordinary word-protected cuts using the bound transcript's Silero speech spans. Stereo sources also contribute separately detected activity from each original channel. Mono and other layouts use the bound transcript's spans. Stereo analysis runs the Silero model bundled by the pinned faster-whisper 1.2.1 package in a local CPU process. It uses the same source seek as the approval master, the standard S1 16 kHz aligned resampler and the original channel layout. Short sources retain full VAD context. Long files use a bounded range with two seconds of context on each side where available. The analysis start aligns to Silero's 512-sample grid. The model SHA-256 is `4cbf549b8326f60f80f2536d9eefeb450a9abe83365a098031c89719f1be17d2`. [Pinned wrapper](https://github.com/SYSTRAN/faster-whisper/blob/v1.2.1/faster_whisper/vad.py)

The recipe freezes the range-relative channel intervals, model identity and CFR cut frames in the existing edit payload. The worker rederives the cuts from that snapshot and the verified transcript. Rendering and subtitle export use the same frozen timeline after a restart. Related edits with the same source range can reuse the snapshot. Changes to the range require new evidence. The existing master identity covers the protected recipe and keeps approval tied to the exact version and artifact. Legacy edits retain their original recipe.

Stereo analysis requires configured local FFmpeg and Factory's existing ASR extra when gathering new intervals. If analysis fails, Review returns an error before creating a version. The render worker uses the frozen intervals without running local inference again. The option helps preserve detected speech and can leave residual clipped edges, particularly when activity on a quieter channel is uncertain.

## Windows acceptance

The test restored the baseline versions from the saved Review trial and used the actual option in Edge on both Russian stereo dialogues. Their source ranges stayed fixed, and the protected masters matched the earlier trial's output bytes. The two narration controls, in Russian and English, used the ordinary pause option. Its durations matched the original saved narration edits, and the dialogue checkbox was off.

| Edit | Ordinary master plan | Protected master plan |
|---|---:|---:|
| Overlapping Russian dialogue | 13.723 s | 23.123 s |
| Russian dialogue residual | 4.410 s | 7.343 s |
| Russian narration control | 31.370 s | Ordinary recipe |
| English narration control | 42.293 s | Ordinary recipe |

A new Factory process opened a copy of the scratch database and media with both protected master files excluded. The normal Review queue generated both masters again, with new job and artifact IDs. The frozen edit payloads, CFR cuts, complete MP4 SHA-256 digests and SRT SHA-256 digests matched their first renders. Both new artifacts passed QA and responded to HTTP byte-range requests. Review rejected attempts to approve the new versions using byte-identical artifacts from the earlier research recipe. [Saved versions, hashes and render receipts](DIALOGUE_PROTECTION_20261211.json)
