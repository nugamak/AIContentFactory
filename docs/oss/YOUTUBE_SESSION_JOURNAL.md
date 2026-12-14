# Inspect one parked YouTube upload

Open Queue, expand the uncertain YouTube job and choose Check local upload journal. The read is account-bound, does not contact Google and cannot resume, approve or retry. A pin records that a session identifier was saved. It does not prove that the local secret is readable or the remote session remains valid. The local ledger counts reserved calls, so it can exceed platform consumption.

## What was checked

On 14 December 2026 the [quota table](https://developers.google.com/youtube/data/determine_quota_cost) and [insert reference](https://developers.google.com/youtube/data/v3/docs/videos/insert) still specify a separate daily bucket of 100 default video starts, 1 per videos.insert. Search has its own 100 and general requests share 10,000 units. The quota model is unchanged, so only facts_checked changed. Project allocations and usage in Cloud Console remain authoritative.

The [resumable protocol](https://developers.google.com/youtube/data/guides/using_resumable_upload_protocol) specifies a status PUT and a server range, but does not establish a separate quota rule for each status or chunk PUT. Neither operation has been marked free or charged as another insert. Factory still blocks private transfer without both rules. Any live test requires explicit permission, project quota evidence, the original channel and exact approved package. Do not start a new upload to resolve an unknown outcome.

Windows, FFmpeg and SQLite with a simulated remote and fixture credentials. One 8,922,935-byte test master per case. Lost acknowledgement at 8,388,608 bytes. The local record acknowledged 0 and showed 8,388,608 potentially sent. On explicit continuation the original session returned 308. Only the remaining 534,327 bytes followed, with 201 and byte equality against the master. One insert, one failed chunk acknowledgement, one status read, one final chunk. No second insert. A separate Retry-After fixture stayed parked without a further data PUT. Headless Chrome opened a copy of that saved journal through the real loopback API. The only inspection request was a GET. Quota unit values used by the transfer fixtures are synthetic. Cross-account reads returned 404 and the read left the ledger unchanged.

Run pytest tests/test_s3_youtube_transfer_worker.py tests/test_s3_youtube_private_operator.py tests/test_s3_bound_upload_sessions.py. Browser checks use e2e/publication-outcome.spec.ts. The crash cases cover process exit before media, after one chunk and after the final bytes. A concurrent continuation is denied. These tests are separate from live service acceptance.

## Postiz

Keep the existing native upload as the sole submission authority. The [Postiz projection](https://github.com/gitroomhq/postiz-app/blob/af3c04653f56898080cd530033bc5c4f1a64d443/libraries/nestjs-libraries/src/database/prisma/posts/posts.repository.ts#L208-L334) has internal post IDs. An internal job or post ID, a pending record, or a scheduler success cannot prove platform publication. Bind a platform video ID to its destination and independently check processing and visibility. Even that observation cannot attest to the original master bytes. No Postiz API, code or dependency was added.
