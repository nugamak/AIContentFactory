# Preparing a YouTube publication locally

An operator can prepare the exact approved edit for the account's selected YouTube channel. Preparation records the destination, the immutable review decision (and therefore its master and SHA-256), and the current source-rights class and revision. The operator can inspect that record after restarting Factory.

## Local API

1. Read the account's saved YouTube channels and show the selected channel. Keep its connection ID alongside the clip and edit the operator is viewing.
2. Call the existing `POST /api/accounts/{slug}/content-items/{item_id}/publication-readiness` with the viewed edit and master. Keep the returned decision, artifact ID and rights revision.
3. Read `GET /api/accounts/{slug}/content-items/{item_id}/versions/{edit_id}/publication-preparations/{connection_id}`. A 404 is expected for an unprepared edit and destination. Show any existing receipt as a historical record. Its `generation` identifies the last successful preparation.
4. On an explicit preparation action, send a `PUT` to the same URL with the UI request header. Use `artifact_id`, `decision_id`, `rights_version` from step 2 and `expected_generation` from step 3 (zero for creation). The response contains the durable publication ID, `PREPARED` state, generation, destination and exact media binding.

The URL identifies the logical operation across restarts and double clicks. Identical current bindings return the existing receipt after a fresh verification of the bytes. A refresh with new rights or a new approval requires the current stored generation. A stale request leaves the receipt in place. A change of clip version uses a different resource. An explicit channel switch can prepare that same edit for a second destination.

On a conflict, show the operator the changed selection, approval, version, master, rights or receipt indicated by the machine-readable error. Refresh the corresponding view before offering the action again. A lost HTTP response can be investigated with the read endpoint.

## Resolving source rights in Review

The edit view identifies the clip’s source with `source.id` and its display filename. Use `GET /api/accounts/{slug}/source-artifacts/{source_id}/rights` to read the current attestation. Show the source and the scope of the change before asking the operator to confirm. Rights apply to every clip from this same source in the account. Each run retains its original rights snapshot.

On explicit confirmation, send `PUT` to the same URL with the UI request header, `expected_rights_version`, `class`, `basis` and `evidence_note`. The evidence rules follow PD-RIGHTSEVIDENCE. A stale form receives `409 RIGHTS_VERSION_CONFLICT`. Keep the draft, read the current record, and require fresh confirmation. Read after an interrupted save as well. Then check publication readiness again for the exact edit and master. A change to UNKNOWN blocks preparation even with a prior creative approval.

Migration 0011 retains superseded attestations in the local database. Use the optional `version` query parameter to read one. Sources upgraded from older databases retain their current evidence. An unavailable older version returns `404 RIGHTS_VERSION_NOT_FOUND`. Free-text evidence stays in the account-scoped domain record. The generic audit records the actor, source, old and new class and version.

## Storage and dispatch boundary

Migration 0010 adds the publications table and two unique parent indexes for account and decision foreign keys. Preparing and recording the audit event share one short write transaction. The file hash is computed before acquiring the writer lock. The selected destination, approval, rights revision and artifact metadata are rechecked while the transaction holds it. A database or audit error rolls back both writes.

Preparation only writes local metadata. It leaves jobs, upload quota, credentials and remote state untouched. Any future submission must independently validate current permission, approval, destination, exact bytes, platform policy and upload authority immediately before dispatch. Production submission and ambiguous-outcome reconciliation have separate acceptance criteria under PD-YOUTUBE and sections 91A and 102–104 of the master specification.


## Previewing private YouTube metadata

Use `POST` on the preparation URL with the suffix `/youtube-package-preview` to inspect the local package. Supply the receipt’s `expected_generation`, a title and an optional description. The returned `video` object contains the text exactly as entered and an explicit private visibility setting. Audience and synthetic-media declarations appear only if the person supplies them. Empty titles, angle brackets, titles over 100 characters and descriptions over 5,000 UTF-8 bytes are rejected.

The Factory rereads the selected channel, current approval and rights, verifies the master bytes, and checks the same receipt before returning the preview. Previewing leaves the database and channel untouched. The receipt is local routing evidence. A future sender must validate its own dispatch authorization, platform policy and current master before sending anything. Remote acceptance, resumable transfer and duplicate reconciliation have separate checks. [Video field limits](https://developers.google.com/youtube/data/reference/rest/v3/videos) · [YouTube upload fields and privacy defaults](https://developers.google.com/youtube/data/reference/rest/v3/videos/insert).
## Confirming a visible recovery marker

Review offers an optional marked preview for an exact preparation. `POST /youtube-marker-preview` on the preparation URL allocates a random marker locally. The same draft and declarations in the same generation return the same marker. Review shows the entire final description, including the separator and visible marker, before asking the operator to confirm. The 5,000-byte limit includes both. No text is truncated.

On explicit confirmation, `PUT /youtube-marker-confirmation` echoes the exact displayed description, title, declarations, marker, generation and previously active marker. The server rechecks the master, rights and destination. It compares the SHA-256 of the UTF-8 description and the canonical private package, then records the binding and audit event in one transaction. A competing confirmation returns a conflict. Replaying the active confirmation is idempotent. Editing the draft clears the confirmation shown in Review. The previous confirmation still applies exclusively to its original bytes until another package is confirmed.

The worker checks the binding before reserving upload quota. A draft carrying an issued marker requires an exact confirmation. An abandoned preview leaves ordinary unmarked jobs available. Once the operator confirms a package, the worker requires its exact digest for that generation. A claimed attempt freezes the binding. Migration 0014 preserves existing attempts without deriving a marker from their text. The ordinary metadata preview remains read-only.
