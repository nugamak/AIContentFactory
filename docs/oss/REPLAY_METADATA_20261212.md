# Replay metadata for Discovery

**Decision: DEFER.** Retain Factory's YouTube Data API source and transcript-based clip selection. It already resolves video duration, channel, statistics and rights hints through `videos.list`. The current video resource has no replay curve. The authenticated channel Analytics API can report audience retention for the authorized channel and video. That report has different metrics and coverage from the public player's Most Replayed curve. [Factory YouTube adapter](../../factory/backend/discovery/youtube.py) · [Data API video resource](https://developers.google.com/youtube/data/reference/rest/v3/videos) · [Audience retention report](https://developers.google.com/youtube/analytics/channel_reports#Audience_Retention_Reports)

## What ran

On Windows Python 3.11 the same five synthetic marker responses reached TubeHaus's `heat_from_next` and yt-dlp's `YoutubeIE._extract_heatmap`. The TubeHaus harness executes the original function with a shared dictionary/list lookup for fixture data. The yt-dlp function runs from its original release wheel. Neither probe starts the full application. Both parsers run on the CPU and need no weights, media or GPU. [Numeric result](REPLAY_METADATA_RESULTS.json)

| Response | TubeHaus points | yt-dlp valid intervals | Observation |
|---|---:|---:|---|
| Ten evenly spaced bands | 10 | 10 | Both agree |
| Eleven bands with gaps and uneven widths | 11 | 11 | Equal spacing on the TubeHaus output moves one start by 1.273 s |
| Three valid bands | 0 | 3 | yt-dlp retains the short series |
| Fourteen rows including malformed values | 15 | 10 | TubeHaus can append a second point when duration parsing fails. Four yt-dlp rows failed the probe's range checks. |
| Missing markers | 0 | 0 | Both return an empty result |

TubeHaus uses an evenly spaced heat line for its own progress bar. yt-dlp preserves the source start and end of each well-formed marker. Any future use as editing metadata needs explicit time intervals and a validated source. The Factory parser kept the synthetic item's duration and license hint even when supplied an extra replay field.

The official service checks used Blender's public Big Buck Bunny video ID. The Data API returned HTTP 403 `PERMISSION_DENIED` and Analytics returned HTTP 401 `UNAUTHENTICATED` without credentials. The local resolver could not resolve the public oEmbed host. These observations establish access limits and supply no live curve. The public player's internal response feeds both tested parsers. YouTube's developer policies restrict API clients from obtaining scraped YouTube data. A future creator-owned Analytics qualification requires the authorized channel and its selected video. [Blender release](https://www.youtube.com/watch?v=YE7VzlLtp-4) · [Analytics query authorization](https://developers.google.com/youtube/analytics/reference/reports/query) · [YouTube developer policies](https://developers.google.com/youtube/terms/developer-policies)

## Sources and replay

- **TubeHaus.** `d793bdd674ddb63e8ef4fec1b1971a150bc736bd`, `replayed_dearrow.py` blob `a8d898a746388283bd358e9e8ed6e61dbeca2c1b`. AGPL-3.0 governs the upstream application. The comparison does not redistribute its source. Its channel search still relies on the private browse responses documented in the [original qualification](REUSE_TRIALS_20261210.md#p5--tubehaus--defer). [Heat parser](https://github.com/biolend83/tubehaus/blob/d793bdd674ddb63e8ef4fec1b1971a150bc736bd/server/parts/replayed_dearrow.py) · [License](https://github.com/biolend83/tubehaus/blob/d793bdd674ddb63e8ef4fec1b1971a150bc736bd/LICENSE)
- **yt-dlp.** Release 2026.12.06 at `8e2116f51251506f0f041f089695a375b528ed4b`. The Python wheel's extractor matches Git blob `fe960f68b327b15265fc90b275d15899cc93b77f`. The core is under the Unlicense. Review the separate notices for packaged dependencies before distributing a binary. [Release](https://github.com/yt-dlp/yt-dlp/releases/tag/2026.12.06) · [Extractor](https://github.com/yt-dlp/yt-dlp/blob/8e2116f51251506f0f041f089695a375b528ed4b/yt_dlp/extractor/youtube/_video.py) · [License](https://github.com/yt-dlp/yt-dlp/blob/8e2116f51251506f0f041f089695a375b528ed4b/LICENSE)

Run this in the existing Factory environment. The probe checks the source blob and wheel SHA-256 before executing the parsers. The check compares a local response fixture and makes no service calls.

```text
python tools/oss-probes/compare_replay_metadata.py --tubehaus PINNED/replayed_dearrow.py --wheel PINNED/yt_dlp-2026.12.6-py3-none-any.whl --output LOCAL_RESULT.json
```
