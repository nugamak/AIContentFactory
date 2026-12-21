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

### Shorts with timed captions

For a **new** permitted original, choose the checkbox «Добавить субтитры из расшифровки в первый мастер Review» in the existing desktop grant dialog. It starts off. Confirm the selected account, origin, exact hash, use and subtitle choice. The equivalent opt-in member in a trusted grant is

```json
"review_clip": {
  "version": 2,
  "min_seconds": 20,
  "max_seconds": 35,
  "topic_words": ["игра", "маршрут"],
  "captions": "PRESET"
}
```

The grant format changes. The first edit still has version number one. Only the explicit v2 preset request can seed a captioned edit. Existing v1 grants keep their original fingerprint and defaults. Switching an existing permission in place is refused. For an existing master, edit captions in Review and save a new edit. The subtitle style and font digest come from the same supported, frozen run preset as manual caption activation. Failure to resolve the preset leaves the suggestion untouched. The queue checks the original grant and snapshot again in the existing transaction that persists the edit and reserves its render. No extra job type or publication action.

### Windows source acceptance · 21 December 2026

Run with the project's Windows test environment, FFmpeg and ffprobe. The form check needs Tk. Use an isolated test directory with no provider credentials.

```powershell
python -B -m pytest -q tests/test_discovery_production.py tests/test_discovery_original.py tests/test_desktop_discovery.py tests/test_review_s21.py
python -B -m pytest -q -s tests/acceptance_discovery_form.py
python -B -m pytest -q -s tests/acceptance_discovery_recipe.py
```

- Baseline [8cd4adaa](https://github.com/nugamak/AIContentFactory/tree/8cd4adaa30a3e4d5923a530bd48417f342657154). The saved YouTube fixture for `gaming` yielded six candidates. Chose the synthetic clutch-round entry `fxVideo0001` because only it has a corresponding generated file and a test editing grant. No inference of popularity. Source SHA-256 `faa999d56a7c5cf21340b952a1c810dee0f79a998eea06acb0cb1095c8c30fcf`. The two runs used identical bytes. A public match alone, expired grant or foreign account started no transfer. Repeated registration used one job and one GET from the test loopback origin.
- A harness that omitted the supervisor's maintenance pass stopped after preview. Including the same `transition.reconcile_fanout` as production then produced the master. The automatic v1 policy kept captions disabled, so the exact version's SRT correctly returned 409. Control artifact `01MABNCX1HMVT5YHZ8ZPR165MJ`, SHA-256 `decacca5f9ec53a972052b8ea77005b37035373fd49f82b1bd01e66ec63bb772`.
- Opt-in v2 fixture through the same workers and maintenance call. Scan `01MABNJAXMTCJGCPD8ZW03MJ25`, observed at `2026-12-21T06:45:33.540378+00:00`. S1 and S2 processed 0.125–31.810 s. Edit `01MABNKAX602CAYVPMZY6WXHK0` returned 200 and 21 SRT blocks containing all 63 scripted words in order. SRT SHA-256 `341c008117ebe9e0345a5c21e3e4099428f52a6245ea02d1a3373448e3813b4a`. Exact Review master `01MABNNJB8W172A3ED3QQQDB1Q`, SHA-256 `e4b939e464d4223ee68f7dc0f39c669784644d45f08542f2cd52eb52808cab7f`. A second account received 404. No decision or publication.
- Both renders have 951 H.264 frames at 1080×1920, a 31.700 s video track and a 31.685 s stereo 48 kHz audio track starting at zero. Checked all 1,487 AAC packet payload digests, PTS, DTS and durations in stream time base 1/48000. The SHA-256 of the sorted-key JSON packet list was `cebc3dee19ba275593cf90988a4dc2f27fc017e61f62c59a28c6c943ad28c4f7` in both runs. Extract frames at 1.0 and 2.1 s. The first cue is visible only in the opt-in frame, neither has text in the gap. To reproduce the control, use version 1 without the captions key in a fresh test directory and expect 409 at the SRT check. Do not change the stored grant.
- Local tests passed 70 targeted cases. Both checkbox states were exercised with a hidden Tk window and confirmation cancelled. The separate positive integration test called the grant function and reopened the API. Its fixture uses an owned moving pattern, a tone and stub ASR. Search data, VAD and words are simulated. The actual worker loop is driven by the test. This does not certify native ASR, installed Factory.exe, a live provider, an unattended supervisor, a shared Builder node, speech quality or an approval. No new dependency or media distribution. Existing font and FFmpeg packaging rules remain.
