# Two synthetic sources to one exact Review master

Stage 4 · 2026-12-21 · Windows · USD 0. [Source baseline](https://github.com/nugamak/AIContentFactory/tree/8cd4adaa30a3e4d5923a530bd48417f342657154) with tests and probes only. The [delivery tests](SOURCE_DELIVERY_CHECKS.md) cover partially successful batches. This trial tests one story and one target. No news service, network reader, tool grant, new queue or dependency.

## Reuse decision

| Pinned source and manifest | Code terms and stack | Checked files | Finding |
|---|---|---|---|
| [ZiChuanLan/freebie-radar](https://github.com/ZiChuanLan/freebie-radar/blob/b28ee3c18fe954fd0b8449c28eda85c6b0945b63/package.json) `b28ee3c18fe954fd0b8449c28eda85c6b0945b63` | [MIT](https://github.com/ZiChuanLan/freebie-radar/blob/b28ee3c18fe954fd0b8449c28eda85c6b0945b63/LICENSE) · Node ≥22.5 | [src/server/enrich/dedup.ts](https://github.com/ZiChuanLan/freebie-radar/blob/b28ee3c18fe954fd0b8449c28eda85c6b0945b63/src/server/enrich/dedup.ts) · [src/server/enrich/normalize.ts](https://github.com/ZiChuanLan/freebie-radar/blob/b28ee3c18fe954fd0b8449c28eda85c6b0945b63/src/server/enrich/normalize.ts) · [tests/dedup.test.ts](https://github.com/ZiChuanLan/freebie-radar/blob/b28ee3c18fe954fd0b8449c28eda85c6b0945b63/tests/dedup.test.ts) | ADAPT the tracking-key idea. Executed only normalize.ts on Node 24.14.1. Freebie grouping, time parsing and case folding are unsafe defaults for editorial identity. |
| [sansan0/TrendRadar](https://github.com/sansan0/TrendRadar/blob/93c400e791d70cade2d1be46f4f9aace9e6efac2/pyproject.toml) `93c400e791d70cade2d1be46f4f9aace9e6efac2` | [GPL v3 text](https://github.com/sansan0/TrendRadar/blob/93c400e791d70cade2d1be46f4f9aace9e6efac2/LICENSE) · Python ≥3.12 · feedparser 6.0.12 | [trendradar/crawler/rss/parser.py](https://github.com/sansan0/TrendRadar/blob/93c400e791d70cade2d1be46f4f9aace9e6efac2/trendradar/crawler/rss/parser.py) · [trendradar/crawler/rss/fetcher.py](https://github.com/sansan0/TrendRadar/blob/93c400e791d70cade2d1be46f4f9aace9e6efac2/trendradar/crawler/rss/fetcher.py) · [tests/test_rss_total_count.py](https://github.com/sansan0/TrendRadar/blob/93c400e791d70cade2d1be46f4f9aace9e6efac2/tests/test_rss_total_count.py) | REFERENCE. Source only. RSSParser.parse accepts several feed formats. Keep item totals separate from matched counts. Its scheduler, network retry and AI ranking would overlap the host. |
| [Mi1ler/news-radar](https://github.com/Mi1ler/news-radar/blob/c861100598437120d5556ded5f279355a703c6b7/pyproject.toml) `c861100598437120d5556ded5f279355a703c6b7` | [MIT](https://github.com/Mi1ler/news-radar/blob/c861100598437120d5556ded5f279355a703c6b7/LICENSE) · Python ≥3.11 · feedparser ≥6.0.11, httpx | [src/scrapers/rss.py](https://github.com/Mi1ler/news-radar/blob/c861100598437120d5556ded5f279355a703c6b7/src/scrapers/rss.py) · [tests/test_rss.py](https://github.com/Mi1ler/news-radar/blob/c861100598437120d5556ded5f279355a703c6b7/tests/test_rss.py) | ADAPT the distinction between feed scope and article identity. Source only. RSSScraper._fetch_feed resolves environment variables and follows redirects. Exclude that transport. Keep full version hashes and scope checks to the account. |
| [DenSul/pipepost](https://github.com/DenSul/pipepost/blob/ae2d9e0a717ce5d3e08854f63f50d05eb6ba57b2/pyproject.toml) `ae2d9e0a717ce5d3e08854f63f50d05eb6ba57b2` | [AGPL-3.0-only](https://github.com/DenSul/pipepost/blob/ae2d9e0a717ce5d3e08854f63f50d05eb6ba57b2/LICENSE) · Python ≥3.11 · defusedxml | [pipepost/sources/rss.py](https://github.com/DenSul/pipepost/blob/ae2d9e0a717ce5d3e08854f63f50d05eb6ba57b2/pipepost/sources/rss.py) · [pipepost/steps/dedup.py](https://github.com/DenSul/pipepost/blob/ae2d9e0a717ce5d3e08854f63f50d05eb6ba57b2/pipepost/steps/dedup.py) · [tests/test_dedup.py](https://github.com/DenSul/pipepost/blob/ae2d9e0a717ce5d3e08854f63f50d05eb6ba57b2/tests/test_dedup.py) | REFERENCE. Source only. RSSSource._parse_feed and the post-publish step separate dry runs from delivered history. Keep Factory job replay and mock receipts. No imported bot or AGPL code. |

No upstream implementation or content is bundled. The feeds, mock copy, FFmpeg test pattern and tone are original fixtures. Code licensing confers no feed, image or republication grant. These comparisons do not establish commercial clearance for any external story.

### Reproduce the upstream counterexample

From the exact freebie-radar checkout, copy only the import-free normalize.ts (Git blob `739e9ec2bce9c8ad36f2c6ffbd15d15e25a1e362`) as freebie-normalize.mts and retain LICENSE beside it. In an empty lab with Node 24.14.1 save the following as freebie-check.mjs and run `node --permission --allow-fs-read=. freebie-check.mjs`.

```js
import {normalizeUrl, urlKey, parseDate} from "./freebie-normalize.mts"
import {strict as assert} from "node:assert"
const base="https://Press.invalid/news/Case?lang=ru"
const cases = {
  tracking: urlKey(base)===urlKey(base+"&utm_source=sample"),
  distinguishesLanguage: urlKey(base)!==urlKey(base.replace("ru","en")),
  caseCollision: urlKey(base)===urlKey(base.replace("Case","case")),
  schemeCollision: urlKey(base)===urlKey(base.replace("https:","http:")),
  refCollision: urlKey(base+"&ref=one")===urlKey(base+"&ref=two"),
  rejectsFile:normalizeUrl("file:///sample")==="",
  malformedKept:normalizeUrl("unlinked")==="unlinked",
  invalidDate:parseDate("2026-02-31T12:00:00Z"),
  tz:parseDate("2026-12-21T11:30:00+05:00")
}
assert.equal(cases.tz,"2026-12-21T06:30:00.000Z")
console.log(JSON.stringify(cases))
```

[Measured values](NEWS_FIXTURE_RESULTS.json) include a case collision, a scheme collision and a rolled-over date. Dropping every query parameter would also conflate languages. Separate fixtures neither establish feed independence in the wild nor resolve syndication.

## Reproduce the Factory path

With the existing test environment and FFmpeg/ffprobe available, run

```powershell
$env:FACTORY_REQUIRE_FFMPEG='1'
python -B -m pytest -q -s tests/test_oss_news_fixture.py tests/acceptance_news_fixture.py
```

42 fixture cases plus one explicit acceptance passed in 72.10 s. Normal discovery runs only the fixture cases. Inspect `test_news_receipt0/receipt.json`, `review.mp4` and `review.srt` under the pytest temporary root. Fresh IDs, timestamps and mock IDs vary. Compare the returned bytes to that run's master. The [reference receipt](NEWS_FIXTURE_RESULTS.json) records the inputs and expected synthetic output.

1. [bulletin](../../tools/oss-probes/news_fixture.py) reads an intentionally narrow, single-entry RSS or Atom envelope. At most eight 8 KiB envelopes, absolute one-second deadline around parsing, 24-hour publication window. Closed transport category, two exact .invalid desks, HTTPS identifiers only. No listener, DNS resolution, redirect following, network timeout or attachment handling. DNS/connect traps exercise the offline path. The deadline check cannot interrupt an in-progress parse. Never expose this fixture parser as a live fetcher.
2. [Controls](../../tests/test_oss_news_fixture.py) cover malformed XML, declarations, markup, unsupported categories and references, local and private destinations, bad offsets, duplicate query keys, oversize, deadline, unknown or nonzero spend, scope mismatch, stale grants and conflicts. Keep path case and language, strip only utm_source. A changed envelope at the same identity with supplied prior history requires editorial review, even for harmless formatting changes. The test passes history explicitly. No persistent feed monitor exists.
3. Two synthetic editorial checks match account and exact source SHA. They supply the event time, two lanes, permitted fact use and expiry. The XML cannot assign those values. One repeated report contributes no extra vote. An injected title never reaches the model. The projected payload contains only the agreed facts, publisher labels and publication dates. [AnyModelProvider.complete](../../factory/backend/ai/providers.py) receives an httpx mock with inert credentials. [validate_shots](../../factory/backend/creative/local_script.py) checks the three-scene RU shape. Matching the scripted fixture is only a test oracle. Neither Qwen inference nor cloud quality was measured here. Reuse that local contract for RU only, then validate claims independently. Local hardware capacity and external rates remain unknown for this task.
4. [Explicit acceptance](../../tests/acceptance_news_fixture.py) uses the existing test harness to seed word times, simulate source prep/preview, create a captioned edit, run the real master worker and read its exact approval-render and SRT via ASGI. 30/30 words, nine cues. H.264 at 1080×1920, 450 frames, one AAC tone, both start at zero and end at 15 seconds. Cross-account read returned 404. No ASR, TTS, artistic video, installed-app check or human acceptance.
5. The pre-decision schedule failed with APPROVAL_REQUIRED. Only the isolated synthetic test DB then used the standard approval fixture. The full copy hit SOCIAL_INVALID_TEXT. The 117-character variant retained both links under the local mock's 120-character limit. The limit belongs to the test adapter. [Social Hub](../../factory/backend/services/social_hub.py) returned a single mock:X receipt. Identical replay returned that job. Changed text under the same request ID failed with SOCIAL_REQUEST_CONFLICT. No approval or post for an owner's master.

## Contract for main and design

Keep the existing account profile and cadence. Bind allowlisted connection IDs, region, languages, include/exclude terms, category, per-day cap, purpose (alert, regular, digest), output, cost ceiling and Review policy in a versioned profile. Require explicit permission, a safe bounded network transport and rights review before live feeds. Official API eligibility, independent corroboration, keyword scoring, live scheduling and retention are open. Neither a headline match nor model confidence can establish truth.

Store one evidence artifact per revision with publisher, optional named author, source link, exact hash, article and event timestamps, evidence, expiry and usage scope. Show both times and source links beside the draft. A correction should show old/new evidence, invalidate prior checks and require a new version. Surface HOLD for conflict, unknown rights, budget or stale evidence. For an exact replay recover the existing job. Recheck all grants at dispatch. Never turn a mock ID into a published link. Preserve the existing review item and master digest when reopening. The [#323 run lookup](https://github.com/nugamak/AIContentFactory/pull/323) applies to Daily finalization only. A shared news profile binding and screen remain to be implemented by the owning teams.
