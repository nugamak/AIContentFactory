# Discovery to S1 via permitted originals

This opt-in path associates a retained CLIP_SOURCE result with an independently supplied original. Search metadata provides no grant. No player URL, thumbnail, transcript URL or search result is a download instruction. See [YouTube API developer policies](https://developers.google.com/youtube/terms/developer-policies). Do not use this feature to copy videos from YouTube.

## Operator setup

Use an existing active Discovery profile, a configured local ASR model, FFmpeg and ffprobe. The existing supervisor must run its normal discovery scheduler, NET and CPU workers and pipeline maintenance. A CPU-only desktop installation without a NET worker will not run the transfer.

### Optional private Windows kit

Build the Windows kit with `tools/windows_beta/build.py --with-discovery` and the usual arguments. This includes the locked ASR libraries from the build cache. The runtime includes the existing faster-whisper package's Silero VAD asset. Whisper transcription weights, generation weights, permissions, credentials and account profiles are not packaged. In Factory.exe, explicitly select the one-session Discovery option and confirm that all active profiles may resume, including scheduled searches that spend YouTube quota. The regular CPU shortcut and GPU mode do not enable NET. The Discovery session enables one NET worker and one CPU worker. It skips model ranking, uses no GPU, starts no AI or publishing worker, and makes no change to startup settings.

On first use select the existing faster-whisper small directory containing model.bin and the other pinned files. Factory imports the verified files into the separate desktop profile using the standard local preparation routine. The original directory is left intact. No automatic download is attempted. Subsequent Discovery sessions verify the profile copy. If verification fails, the session stops before starting the supervisor. The ordinary local mode is still available.

The permission file below must still be provided separately. The desktop data directory is `Factory Beta/data/desktop-local`. Live search requires a separately configured YouTube Data API credential and quota. A fixture is only evidence of operation on controlled metadata. No scheduler, system startup setting, paid AI or publisher is enabled by adding this feature.

On a trusted host, place a UTF-8 JSON file in the application data directory at `permitted-originals/<account_id>/<profile_id>.json`. Keep it outside the repository and restrict writes to the operator. Replace all example fields with verified values. Use the internal account ID, current profile ID and revision. Replace the file atomically. No credentials in this file, in the origin, or in rights notes.

```json
{
  "version": 1,
  "account_id": "REPLACE_WITH_ACCOUNT_ID",
  "profile_id": "REPLACE_WITH_PROFILE_ID",
  "profile_version": 1,
  "origin": "http://127.0.0.1:47189",
  "originals": [
    {
      "external_id": "demo0000001",
      "sha256": "0000000000000000000000000000000000000000000000000000000000000000",
      "size": 1,
      "max_seconds": 180,
      "expires_at": "2000-01-01T00:00:00Z",
      "rights_class": "OWN",
      "basis": "Replace with a verified basis for local processing",
      "evidence": "Replace with the operator's evidence reference",
      "use": "CLIP_ONLY"
    }
  ]
}
```

- Supply a dedicated operator-controlled HTTPS origin or loopback HTTP on 127.0.0.1 port 1024 or higher. Fixture mode accepts only loopback. The file server must return the MP4 at `/<sha256>.mp4` with HTTP 200, exact Content-Length and identity encoding. Redirects, proxy settings and player extraction are excluded. Do not expose private originals publicly.
- Each entry permits one exact mapping from an 11-character video ID. Do not infer this mapping from a title. The file limit is 512,000 bytes for up to 100 grants. Ambiguous IDs and invalid entries are skipped. A profile edit requires rebinding. Remove the entry or pause the profile to stop outstanding transfers before activation.
- The permission expires at a timestamp with offset. It covers local acquisition and clipping only. It does not erase previously stored data. Separately handle retention and any revocation on existing artifacts. Publishing readiness rejects the processing attestation even for OWN. Independent rights confirmation and the exact Review decision remain necessary.

## Operation and recovery

A completed scan atomically enqueues a NET job for each eligible match. The existing Queue reports attempts and the Discovery result links to the transfer and its clipping run. On failure check the origin, disk, model and grant. The existing upload path is available for a separately authorized file. A reference can inform an independent script without ingesting the file.

Size is bounded by the smaller of the upload setting and 2 GiB. Duration is capped at the grant limit up to four hours. The worker verifies the digest, video stream, permission, account, profile and lease before committing an artifact and its S1 run. Temporary failures may restart a transfer from byte zero, up to three attempts. Stale staging data uses normal cleanup. A committed run survives a lost completion acknowledgement. Repeated scans reuse the job for an unchanged permission. A changed grant cannot silently modify rights on an existing source.

S1 suggestions can overlap. They are alternatives for Review, not independent publication instructions. This feature does not imply semantic uniqueness, full visual analysis, automatic approval or a live upload.

Run the isolated tests with `python -m pytest -q tests/test_discovery_original.py tests/test_s3_publication_readiness.py`. No provider credentials are needed.


## Optional automatic production of one master

A grant may additionally contain this member inside the individual original entry.

```json
"review_clip": {
  "version": 1,
  "min_seconds": 18,
  "max_seconds": 24,
  "topic_words": ["sailing", "game", "phone"]
}
```

This is a local speech filter. It matches all of one to eight separate alphanumeric words, using the existing S1 token normalization. It checks the source range against inclusive integer-second bounds (1–180), the surrounding word timings and sentence punctuation. A word of zero length, a clipped word or a missing sentence boundary disqualifies a suggestion. The rule cannot infer meaning, score action in silent footage, guarantee a clean audible boundary, or infer ownership. Do not rely on it as visual QA.

The S1 quality transaction schedules one CPU job for the original. It requests the highest-ranked matching QA-passing suggestion through the existing S2 renderer. The original, its permission, profile, account, job lease and item versions are checked again at the S2 transaction. The first request creates the immutable seed edit with actor `policy:discovery-review-v1` and reserves its render together. A lost completion acknowledgement reuses this edit. No Review decision is recorded. No subsequent suggestion is rendered automatically.

Discovery links to the selected clip. Check the actual render status and play the master in Review. If a user has started editing or no suggestion matches, the alternatives remain in Review. Terminal render failures use the usual Review recovery. This setting applies to new sources only. Existing transfers keep their original identity when the optional member is omitted. Editing a grant is not a request to process an existing source again.
