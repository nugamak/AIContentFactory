# Local reference cut

Export the production packet from an account's daily entry. In each shot choose a pinned PNG, JPEG or H.264 MP4 from that account. The editor uses the frozen shot timing and checks the current character version for withdrawal or changed permissions. Selections require a fictional cast and documented OWN or LICENSED rights with no exclusions or real-person likeness.

### Bring a shot back from a provider

In the account’s Daily assignment, expand **Edit a video from references**. Open **Import a take from a provider** under the intended shot to read its frozen prompt. If you have already made a take with an external application or website, choose the local H.264 MP4 (up to 4 MiB), identify the provider, record your editing permission and confirm that no real person appears. Factory sends no prompt or reference to the provider.

Choose **Attach to this shot**, then select that take in the shot’s source list. The edit uses the picture track. Add narration separately when needed. The existing assembly job pins the account, frozen packet, shot direction, source SHA-256 and permission record. Its receipt identifies the provider as reported by the operator. **Withdraw for this shot** removes that permission and prevents further assembly or retrieval through the Daily edit. Previously exported copies remain with their recipients.

The completed edit can be played in Daily and handed to a new Review. Permission for local editing does not grant publishing rights or approve a master.

Run from the same installation and data directory as the account. Repeat `--shot` once per shot in storyboard order.

For detailed motion references, an operator can set `FACTORY_REFERENCE_CUT_VIDEO_CRF=18` in the worker or CLI environment before rendering a new cut. The value controls libx264 quality when recompressing video shots. Smaller values preserve more detail and increase file size. The allowed range is 0 through 51. The receipt of a cut using this setting records `reference_video_crf`. An unset value uses the encoder's default. Reopening an existing Daily export retrieves its original media and receipt.

For a centered 2D move on an individual still, select its image in the daily assembly form and check **Zoom in on shot**. On the CLI, add `--push-in-shot 2` (where 2 is the shot number). Repeat the flag for additional stills. The cut fits the image to the shot canvas, then moves from the original framing to 1.25× over its full duration, easing at both ends. The frame receipt records `camera_effect: push_in_2d`. The effect runs locally in FFmpeg on the CPU.

```text
factory creative-cut --account gaming --packet production.json --shot SHA1 --shot SHA2 --shot SHA3 --out new-export
```

To reorder the finished shots while keeping narration on its own track, export a [portable editing project](oss/EDITABLE_TIMELINE.md).

To include narration, upload a standalone PCM WAV into the same account and add `--narration DIGEST --narration-rights OWN --narration-evidence "Permission to edit this original recording"`. Use LICENSED when appropriate. Character-planning voice references are ineligible. Mono and stereo recordings up to 15 seconds are accepted; the recording starts at zero, with silence after its end. Without narration the audio is silent.

The output is a 15-second reference edit at 24 fps, with the frozen plan's aspect ratio and resolution. A still holds for its shot, a video must cover its shot, and its original audio is discarded. The file size limit for each reference is 4 MiB. Fixed 480p, 720p and 1080p plans are supported. Open `new-export/cut/reference-cut.mp4` to inspect the result. The adjacent `receipt.json` records source digests, permission-evidence digests, timings and the output SHA-256. Keep the receipt with the file.

Use the same account's normal Ingest and Review flow for the exported file. A silent or short recording can legitimately produce zero reviewable clips under S1. Approval and publication each use their existing gates. This local edit consumes no generative model and creates no platform post.
