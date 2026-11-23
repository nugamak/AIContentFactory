# Preparing a YouTube publication locally

An operator can prepare the exact approved edit for the account's selected YouTube channel. Preparation records the destination, the immutable review decision (and therefore its master and SHA-256), and the current source-rights class and revision. The operator can inspect that record after restarting Factory.

## Local API

1. Read the account's saved YouTube channels and show the selected channel. Keep its connection ID alongside the clip and edit the operator is viewing.
2. Call the existing `POST /api/accounts/{slug}/content-items/{item_id}/publication-readiness` with the viewed edit and master. Keep the returned decision, artifact ID and rights revision.
3. Read `GET /api/accounts/{slug}/content-items/{item_id}/versions/{edit_id}/publication-preparations/{connection_id}`. A 404 is expected for an unprepared edit and destination. Show any existing receipt as a historical record. Its `generation` identifies the last successful preparation.
4. On an explicit preparation action, send a `PUT` to the same URL with the UI request header. Use `artifact_id`, `decision_id`, `rights_version` from step 2 and `expected_generation` from step 3 (zero for creation). The response contains the durable publication ID, `PREPARED` state, generation, destination and exact media binding.

The URL identifies the logical operation across restarts and double clicks. Identical current bindings return the existing receipt after a fresh verification of the bytes. A refresh with new rights or a new approval requires the current stored generation. A stale request leaves the receipt in place. A change of clip version uses a different resource. An explicit channel switch can prepare that same edit for a second destination.

On a conflict, show the operator the changed selection, approval, version, master, rights or receipt indicated by the machine-readable error. Refresh the corresponding view before offering the action again. A lost HTTP response can be investigated with the read endpoint.

## Storage and dispatch boundary

Migration 0010 adds the publications table and two unique parent indexes for account and decision foreign keys. Preparing and recording the audit event share one short write transaction. The file hash is computed before acquiring the writer lock. The selected destination, approval, rights revision and artifact metadata are rechecked while the transaction holds it. A database or audit error rolls back both writes.

Preparation only writes local metadata. It leaves jobs, upload quota, credentials and remote state untouched. Any future submission must independently validate current permission, approval, destination, exact bytes, platform policy and upload authority immediately before dispatch. Production submission and ambiguous-outcome reconciliation have separate acceptance criteria under PD-YOUTUBE and sections 91A and 102–104 of the master specification.


## Previewing private YouTube metadata

Use `POST` on the preparation URL with the suffix `/youtube-package-preview` to inspect the local package. Supply the receipt’s `expected_generation`, a title and an optional description. The returned `video` object contains the text exactly as entered and an explicit private visibility setting. Audience and synthetic-media declarations appear only if the person supplies them. Empty titles, angle brackets, titles over 100 characters and descriptions over 5,000 UTF-8 bytes are rejected.

The Factory rereads the selected channel, current approval and rights, verifies the master bytes, and checks the same receipt before returning the preview. Previewing leaves the database and channel untouched. The receipt is local routing evidence. A future sender must validate its own dispatch authorization, platform policy and current master before sending anything. Remote acceptance, resumable transfer and duplicate reconciliation have separate checks. [Video field limits](https://developers.google.com/youtube/data/reference/rest/v3/videos) · [YouTube upload fields and privacy defaults](https://developers.google.com/youtube/data/reference/rest/v3/videos/insert).
