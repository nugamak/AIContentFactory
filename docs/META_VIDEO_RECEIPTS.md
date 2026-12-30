# Studio · one Meta Video 2 receipt

## What the public contract establishes

Checked on 2026-12-30 against Meta's developer documentation. Recheck the
project's eligibility, rates, retention, rights and operator approval before
any live request. The public contract cannot establish access for an account.

- [Video generation](https://dev.meta.ai/docs/muse-video) describes the
  authenticated JSON create, resource lookup and MP4 content lookup. The
  existing Studio recipe uses one text prompt, model `muse-video-2.0`,
  duration 15 seconds, ratio 9:16 and resolution 720p. No media inputs.
- [Video schemas](https://dev.meta.ai/docs/api-reference/videos/schemas)
  require a string duration in the returned resource. The resolution
  field `size` may be absent, even on a completed response. An error's
  retry hint refers to creating another video, which Studio cannot do
  within this grant.
- [Standard rates](https://dev.meta.ai/docs/pricing-rate-limits) list USD
  0.08 per second of generated video, with audio included. This recipe
  reserves USD 1.20. No input-video seconds are involved. A completed
  job, failed job or missing result provides no final accounting evidence.
- [Geographic policy](https://dev.meta.ai/legal/geographic-use-policy)
  includes prohibited territories such as Russia and separate restrictions
  on Muse Video 2 in Illinois and Texas. Eligibility must be established
  before issuing a permit. An offline test never authorizes a live call.

## Receipt checks

Keep the [one-shot permit, budget and submission rules](WORKFLOW_CONTRACT.md#q-one-manually-commissioned-meta-video).
An ambiguous POST cannot be replayed. Each lookup still requires the
recorded ID and the existing job, account, grant and lease checks.

The Meta adapter accepts an omitted `size` only at the metadata boundary.
An explicit null, empty string or value other than `720x1280` blocks the
download. The separate simulator protocols still require the size for
a completed job. Only the authenticated content endpoint may supply
bytes. A CDN URL cannot replace it. The bounded receiver still checks
the 16 MiB limit, dimensions, aspect ratio, duration and decoded video
and audio before Studio can create a source. The existing finalizer
must produce the exact pinned Review master before the job can be READY.

## Interrupted delivery

Meta's [error handling guide](https://dev.meta.ai/docs/error-handling)
describes transient failures. The local policy distinguishes the operation
that failed.

| Observation | Existing Studio job |
|---|---|
| POST reply missing, ambiguous or invalid | Stop for reconciliation. The original reservation and submission claim remain in force. |
| HTTPX `ReadError` or `ReadTimeout` during an authorized GET | Defer the same operation through Studio polling. Discard any partial bytes. Revalidate status before a new content GET. |
| Inconsistent metadata, malformed media, denied GET or failed generation | Stop. Do not retry generation, infer a refund or expose a new Review master. |
| Poll window exhausted | Preserve the ID, mark the call `OUTCOME_UNKNOWN / TIMEOUT` and retain the estimate. No manual paid retry. |

Use the existing 15-second polling interval for those read interruptions.
The first deferred read starts the existing ten-minute window. Further
reads cannot extend it. A reclaimed lease must still observe the recorded
minimum wait and deadline. HTTP 429 and 503 retain their separate
`Retry-After` handling. No retry loop runs inside the transport.

## Reproduce offline

Run `python -m pytest -q tests/test_meta_video_wire.py tests/test_studio_meta.py`
with the project's FFmpeg and ffprobe available. The wire tests use an
in-memory transport. The integration cases use disposable SQLite profiles,
synthetic media and test-only grants, with the network transport blocked.
They cover a completed resource without size after a worker restart,
a landscape MP4 without size, a lost create acknowledgement, a restored
profile, budget reduction, cancellation and an unverified MP4. Inspect the
mock request counts, call state, estimate, missing actual charge and
account-scoped Review download together. A partial content read followed
by successful recovery uses one POST, two status GETs and two content GETs.
The repeated-timeout case advances only Studio's clock and verifies that
the early lease and the deadline lease do not read from the provider.
