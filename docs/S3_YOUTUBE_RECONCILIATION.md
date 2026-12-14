# Recovering an uncertain YouTube publication

An interrupted upload may already exist on YouTube. Under PD-YOUTUBE and sections 102–104, the first recovery operation checks the previously bound resumable session. It sends an empty PUT containing the original byte length. A valid contiguous range reports how much of the master the server received. A completed video response must identify a video owned by the expected channel and report an accepted upload state. A failed session check keeps the outcome unknown.

If the attempt has no saved session, or the session has expired with HTTP 404, the reader can check the original channel's bound uploads playlist within a caller-supplied page budget. It verifies the playlist and uploader, compares both video ID fields and requires a complete line containing the original marker. An opaque marker has the form `aicf:` followed by the 32 lowercase hexadecimal digits of a random UUIDv4. For an operator-confirmed package, the entire observed description must also match its original UTF-8 SHA-256. A marker copied into different text, duplicate matches or an incomplete scan leave the outcome unknown.

The local runtime obtains the confirmed marker and digest by matching the original attempt's publication, generation and package digest. Historical attempts have no inferred marker.

### Checking the original channel's uploads

An explicit call to `UploadSessions.reconcile` can supply a positive `page_budget` and a `ChannelVerification` reader. The default is zero pages. The original session takes priority. A missing session binding or an actual HTTP 404 permits the optional read. A broken vault entry, an unpriced status probe, a timeout or an inconclusive session response leaves the attempt unresolved.

The reader uses the original connection's cached read-only grant. It requests the account's own channels through `channels.list(mine=true)` and reads `contentDetails.relatedPlaylists.uploads` from the matching channel. It checks at most four pages of 50 channels to establish one unambiguous match. Playlist pagination has its own caller-supplied limit of 1–20 pages. The playlist ID is verified during this observation and is never inferred from the channel ID or accepted from the operator.

When a complete scan identifies one candidate, a separate `videos.list` must confirm the same video ID, uploader, accepted upload state and exact operator-confirmed description on the video itself. Each Data API read reserves quota for its own method and account. A destination switch or changed attempt invalidates the observation. Even a match leaves the original job parked. The separate settlement command still requires evidence from the original session. The UI and scheduler do not request these reads automatically.

A positive observation identifies the remote video. Public visibility, processing completion and the durable publication state require their respective evidence. This reader cannot upload any media, create a replacement session or requeue a job.

## Runtime boundary

### Binding the original session

The worker-side `UploadSessions.begin` takes the original lease, a trusted upload grant and an explicit initiation transport. It claims the job's exact private metadata and approved master before calling that transport once with the private metadata and master byte count. The initiation response must identify one supported HTTPS session in its Location header. This interface has no default sender and does not transfer media.

Revision 0013 adds one nullable digest to the attempt. The first validated response pins the SHA-256 of the exact session URI in SQLite before writing and reading back the URI in the credential vault. The vault locator binds the account, connection, channel, publication, generation and original quota reservation. Recording a late response checks the original lease digest and exact submitted package even when that lease has since ended. A different URI is refused. If the worker dies between the two stores, the digest survives. The original response can repair a missing vault entry. Missing, conflicting or unavailable session evidence never authorizes a second initiation.

For an uncertain attempt, `UploadSessions.reconcile` loads that recorded binding, checks the selected channel, verifies the vault value against the digest, and calls the existing session reader. It books its own status check against the original account. A change to the destination or attempt while the request is outstanding invalidates the observation. A matching video is remote evidence only. The original upload reservation and the queue state remain available for separate outcome settlement. An older attempt without a digest makes no session request. The application supplies neither a guessed recovery marker nor an inferred price for this operation.

### Resolving an uncertain job

Queue shows the saved result of a check on the original upload job. Expanding the row reads the local database. The Queue page does not initiate reconciliation, spend provider quota or retransmit media. Existing attempts start with no saved observation.

| Result shown in Queue | Evidence |
|---|---|
| Video confirmed | The original session or a verified scan identified a specific video on the expected channel. The row shows its video ID. Visibility and settlement require separate evidence. |
| No match found | The scan reached the end of the verified uploads playlist without finding the confirmed package. The video could still exist. |
| Inconclusive | The check could not establish the outcome. Examples include a page limit, an incomplete session or an unavailable credential. |

Concurrent checks are ordered by the sequence allocated when each check starts. Queue uses the newest check in that order with a saved outcome. A crash before completion leaves the previous completed check visible. Every observed outcome leaves duplicate submission blocked. Once the original job has an authoritative receipt, Queue shows that receipt and retains the earlier observations in the database.

The explicit operator command `UploadSessions.resolve` checks the original session again before recording a result. A successful status read must identify the expected channel's uploaded or processed video. A local transaction records UPLOAD_ACCEPTED and the video ID, completes the parked job and writes one audit event linking the original upload reservation to the separate status read. A still-running worker completes through its normal lease. The existing Queue and account-scoped submission view can then show the receipt.

The original upload keeps its counted reservation and unknown HTTP status until a genuine upload response arrives. A repeat after confirmation reads the local receipt. Overlapping operator commands for the same attempt share a mutex. An incomplete, unavailable or expired session leaves the job parked. This command has no byte-transfer or public-visibility action.

The recovery adapter requires the original account, channel, connection, publication generation, expected master size, scoped bearer and caller-supplied transport. It reads a saved session only at the supported HTTPS Google endpoint. It sends at most one status probe per invocation. It makes bounded playlist reads, each booked with `playlistItems.list` for the same account. A refused booking prevents transport. A connection failure and a request whose response is lost are accounted for differently.

The session status request also requires a versioned `resumable.status` quota rule. The official resumable protocol specifies the empty PUT; the published quota table identifies the upload initiation method but does not establish a separate numeric charge for this session probe. The shipped config has no inferred amount. Tests supply an explicitly synthetic charge. Integration with a live publisher still requires verified accounting, an authenticated upload transport, and the established owner consent and transmission gates. This change exposes no live UI or scheduler trigger.

A successful status probe returning HTTP 308 ties its contiguous byte count to the separate read reservation. An invalid range, ambiguous redirect or unconfirmed video records a charged error under the configured rule. A request that received a valid 308 with `Retry-After` also consumes the configured units and leaves the attempt parked. A lost response retains the reservation's cost. Only a failure known to precede dispatch releases it. On recovery, the transfer must also match the observed prefix against the original session and the range it could have sent.

[Google resumable session protocol](https://developers.google.com/youtube/data/guides/using_resumable_upload_protocol) · [Uploads playlist item fields](https://developers.google.com/youtube/data/reference/rest/v3/playlistItems) · [Quota cost reference](https://developers.google.com/youtube/data/determine_quota_cost).
## Transferring the approved master

`factory youtube private-session --account SLUG --confirmation FILE --master-sha256 SHA` checks the exact JSON returned by Review's package confirmation against the current approval, rights, selected channel and configured quota rules. The default action is local. The command accepts no bearer or resumable URI on the command line.

An explicitly authorized `--send-one-private` requests a separate short-lived upload credential, verifies its scopes and single channel, and targets only the original PUB job in the business queue. General workers leave this stage for the authorized worker. `--resume-original` may transmit bytes and requires separate operator intent. The shipped quota policy lacks verified rules for `resumable.status` and `resumable.chunk`. Either missing rule prevents a new send before Google consent. Fixtures use synthetic rates. Configure real costs only from evidence applicable to the operator's project and quota policy.

Migration 0016 creates a transfer journal for new confirmed submissions. An approved master is copied to a private temporary file under the job directory while its size and SHA-256 are checked. The worker sends that snapshot in 8 MiB chunks, with a shorter final chunk. Temporary storage must accommodate the whole master. The journal distinguishes a provider-acknowledged prefix from the last range that could have left the process. The worker commits the range and its quota reservation before the media PUT.

Cancellation stops further ranges while an already dispatched request can still complete. A lost response or a crashed worker parks the original job. Recovery requires a fresh, quota-booked status of the pinned session and a contiguous prefix inside the journal's possible range. Missing evidence, an expired session, a contradictory range or a legacy attempt without a journal cannot authorize another media PUT. A confirmed final response names the same channel and video. Private visibility requires a separate check of that video.

## Export the confirmation from Review

On the exact approved master, check publication readiness and open the locally prepared channel. In YouTube metadata preview include a visible recovery marker, check the private preview and confirm the exact description. Choose **Download confirmation JSON**. After reopening, enter the same metadata and declarations and check the marked preview to recover the current confirmation. Changes invalidate the previous offer.

The local export rechecks the account, selected channel, generation, rights, decision and master digest inside the existing preparation flow. The confirmed marker and entire private video payload must still match. An already claimed submission blocks export. No new confirmation is written. Keep the JSON private. It contains internal identifiers, title, description and marker. No credentials or session URI are needed. Check the full digest against the reviewed master independently of the filename.

Use the default local check documented above on a trusted installation with the same database. This file authorizes no network action. The shipped quota policy still yields RECOVERY_QUOTA_UNCONFIGURED until both session costs are verified. No upload or approval controls were added.

Windows acceptance on base 5e4751e3b6cd9ade8071635c506245000e482ca8 used a disposable account, synthetic channel and test approval with actual FFmpeg media. Chrome, SQLite and the real loopback routes produced a downloaded object identical to the confirmation response. The default CLI check stopped at the quota gate. With test-only quota entries in memory, the same JSON passed check for the original master. Zero submission attempts and zero quota entries. No Google connection or live acceptance. Reproduce with tests/test_s3_confirmed_marker.py, tests/test_s3_youtube_private_operator.py and e2e/review-publication-readiness.spec.ts.
