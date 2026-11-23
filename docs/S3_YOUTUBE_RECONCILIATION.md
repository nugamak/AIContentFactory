# Recovering an uncertain YouTube publication

An interrupted upload may already exist on YouTube. Under PD-YOUTUBE and sections 102–104, the first recovery operation checks the previously bound resumable session. It sends an empty PUT containing the original byte length. A valid contiguous range reports how much of the master the server received. A completed video response must identify a video owned by the expected channel and report an accepted upload state. A failed session check keeps the outcome unknown.

If the attempt has no saved session, or the session has expired with HTTP 404, reconciliation may read the original channel's bound uploads playlist. The caller supplies the maximum number of pages. The reader uses an exact line containing the saved attempt marker, verifies the playlist and uploader and compares both video ID fields. An opaque marker has the form `aicf:` followed by the 32 lowercase hexadecimal digits of a random UUIDv4. This module never adds that marker to a video. Future submission must bind the exact marker used for that attempt. Duplicate matches, incomplete scans, unknown permissions and absent results leave the outcome unknown.

A positive observation identifies the remote video. Public visibility, processing completion and the durable publication state require their respective evidence. This reader cannot upload any media, create a replacement session or requeue a job.

## Runtime boundary

The recovery adapter requires the original account, channel, connection, publication generation, expected master size, scoped bearer and caller-supplied transport. It reads a saved session only at the supported HTTPS Google endpoint. It sends at most one status probe per invocation. It makes bounded playlist reads, each booked with `playlistItems.list` for the same account. A refused booking prevents transport. A connection failure and a request whose response is lost are accounted for differently.

The session status request also requires a versioned `resumable.status` quota rule. The official resumable protocol specifies the empty PUT; the published quota table identifies the upload initiation method but does not establish a separate numeric charge for this session probe. The shipped config has no inferred amount. Tests supply an explicitly synthetic charge. Integration with a live publisher still requires verified accounting, an attempt-specific credential-vault record, durable fencing, and the established owner consent and transmission gates. This change exposes no live UI or scheduler trigger.

[Google resumable session protocol](https://developers.google.com/youtube/data/guides/using_resumable_upload_protocol) · [Uploads playlist item fields](https://developers.google.com/youtube/data/reference/rest/v3/playlistItems) · [Quota cost reference](https://developers.google.com/youtube/data/determine_quota_cost).
