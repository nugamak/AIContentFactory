# YouTube submission and worker recovery

An explicit local publication preparation identifies an approved edit, master and destination. A submission attempt records the later point at which a worker may send that private package (FA-SIDEFX and PD-YOUTUBE). The application has no enabled route or scheduler for starting a YouTube upload.

The worker-side service uses a running PUB job for the same account, publication, generation and selected channel. A trusted credential adapter must supply the actual account, connection, channel and upload scope. The S3-C read-only grant is insufficient. The job supplies the final private video metadata, including any operator-visible recovery marker already added to its description. Scheduled publication and additional fields are refused.

The explicit worker entry point `initiate_private_upload` accepts a caller-supplied transport and bearer. Inside the original claim transaction it requires the exact operator-confirmed private package before reserving upload quota. It then issues one resumable initialization POST containing those metadata bytes and the approved master size. The existing session capture validates the response and binds its Location to the same attempt. No media bytes are read for transmission or included in the request. Queue polling and worker startup do not call this entry point. Live use requires an upload credential bound to the selected channel and a transport configured for zero retries. The local acceptance uses an in-memory transport. [YouTube resumable upload protocol](https://developers.google.com/youtube/data/guides/using_resumable_upload_protocol)

Before claiming, the service verifies the approved master's actual bytes. A short writer transaction rechecks the exact review decision, current source rights, preparation generation, selected channel, job payload, lease and stop switch. The transaction calls the upload quota guard's reservation method on the same connection and records the ticket together with the immutable attempt. Its caller receives the exact metadata bytes, master hash, size and relative path only after commit. A future sender must stream the verified file and use the returned metadata. The local relative path must remain private.

## Restoring a database backup

Keep publication workers stopped while inspecting a restored database. An online SQLite backup includes the job, attempt and quota ledger as of one point in time. If the backup contains a submission claim, recovery preserves the original reservation and parks the job. If it contains the accepted receipt, recovery completes that job with its original video ID.

A backup taken before the claim can contain a runnable job and no upload receipt. The upload may have happened after that backup. Compare the restored records with newer receipts or the original channel's upload history before enabling publication workers. If the outcome is uncertain, keep the job stopped until the original attempt can be reconciled.

## Recovering the worker

| Interruption | Durable evidence | Recovery |
|---|---|---|
| Before the claim commits | No attempt or corresponding quota reservation survived | A current worker can repeat all checks and make one claim. |
| After commit, while the original lease is held | SUBMITTING and one counted reservation | Keep the original claim. A repeated call cannot obtain a second claim. |
| After commit, once that lease is lost | Recovered attempt becomes PUBLISH_STATUS_UNKNOWN. The original reservation still counts. | Reconcile the original session or bound channel marker under §102–104. The same job, a replacement job and a new preparation generation cannot bypass this boundary. |
| The original upload response arrives | Its HTTP status and video resource identify an accepted video on the bound channel. | Atomically store UPLOAD_ACCEPTED and its remote ID and settle the original reservation. A later timeout cannot erase this outcome. |

Supervisor recovery and worker failure consult the durable attempt before applying the queue's retry policy. A job interrupted before its claim uses the existing retry/backoff rules. Once claimed, an uncertain job parks in PUBLISH_STATUS_UNKNOWN and cannot be leased or requeued manually. A confirmed private upload completes the job with its bound video ID. A matching late response can complete the parked job in the same transaction as the attempt and quota settlement.

The same rule applies when a handler returns, defers or the operator stops the local job. The queue takes the video ID from the recorded receipt. Stopping a claimed job releases its lease and reports whether cancellation actually occurred. If the upload may have reached YouTube, the operator sees the uncertain outcome and the original reservation remains counted. Before a submission claim exists, deferral and cancellation retain their ordinary behavior.

The cutoff is conservative. A worker can stop just after commit and before sending any bytes. The database cannot distinguish that case from an accepted upload whose response was lost. A transport reporting a timeout can mark that original attempt unknown while its lease is still held. Only the trusted upload adapter may supply the original response. A later read-only observation has its own HTTP status and quota booking. Persisting such observations, credential/session storage and live user acceptance remain separate integration work. Public visibility must be verified separately. A database containing attempt evidence refuses downgrade past revision 0012.
## Checking an accepted upload in YouTube Studio and Queue

Opening job details displays the original receipt. The Studio link opens that video's editor in a new tab. The separate **Check visibility on YouTube** action requests a fresh observation. A background refresh of the queue does not perform this operation.

The explicit POST to `/api/accounts/{slug}/publications/{publication_id}/visibility` takes the displayed `expected_video_id`. The server verifies the account, accepted receipt and selected channel before using an existing read-only connection. Missing authorization requires channel verification in platform settings. The check books one `videos.list` lookup in the reading account's quota ledger, with no automatic retry. The upload reservation, job, original approval and media remain unchanged.

A full identity match returns the observed privacy and upload status with a UTC timestamp. Only the combination of `processed` and `public` supports the UI's public result. Private, unlisted, unprocessed, failed, rejected or deleted videos have distinct outcomes. An empty, ambiguous or mismatched response leaves the result unknown. A later manual check replaces the displayed observation.

On November 2, 2026, Google removed the general private lock for unverified API projects. Omitting privacy can result in a public upload. Factory therefore continues to require explicit `privacyStatus: private` in its upload package. The read operation does not change visibility. [YouTube API revision history](https://developers.google.com/youtube/data/revision_history) · [Upload fields](https://developers.google.com/youtube/data/reference/rest/v3/videos/insert) · [Video status](https://developers.google.com/youtube/data/reference/rest/v3/videos) · [Quota for the lookup](https://developers.google.com/youtube/data/reference/rest/v3/videos/list).
