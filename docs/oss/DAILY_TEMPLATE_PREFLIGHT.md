# Daily launch from a saved template

## User path

1. In Creative Library, open Storyboard, choose a workflow template and save a 15-second storyboard.
2. Select **Open Daily to launch**. Check the storyboard and template revisions, date, shot count, frame format, local FFmpeg provider and external provider charges. Choose **Prepare template assignment**. Preparation pins the saved version and creates no render job.
3. Open the dated assignment. Under **Edit a video from references**, select authorized media for each shot, confirm local editing and render. Select a WAV here if the composition requires audio.
4. Confirm rights and the appropriate audio intent, then send the result to Whole Review. Render the exact Review master, play it and download its MP4. Review decisions remain an explicit human action on the current master.

A local-template assignment has one account/date slot. A different assignment already pinned to that date blocks preparation. The shared one-off assignment rule also protects any saved Daily profile, even a paused profile. Use the existing Daily workspace for scheduled accounts. Changing the selected date updates the link so it can be reopened directly. An existing template assignment resolves by its saved ID even outside the regular Daily history window.

The provider check covers existing FFmpeg and ffprobe files, the pinned Inter font and the queue stop switch. The displayed zero is the external provider charge for this local CPU edit. Runtime availability still depends on the worker and local files. The server rechecks the supplied quote before making an assignment and again before enqueuing the edit, binding the second quote to the frozen production packet. Existing assembly validation still checks the chosen media and rights.

This is a reuse of Factory's one-off Daily assignment, reference editing, CPU queue, FFmpeg and Whole Review. The external comparison informed the idea of showing a saved plan, provider and cost before launch. The implementation uses Factory's own UI and code.

## Windows acceptance

Edge and FFmpeg 9.0.2 processed three synthetic PNGs. The browser test reopened the dated v1 assignment, selected the images and confirmed rights, rendered the cut, opened Whole Review, played and approved the synthetic master, and downloaded it. The browser recorded zero off-origin requests. The existing worker logged one Daily assembly (2.71 s) and one approval render (22.56 s), both on their first attempt. The browser scenario took 52.3 s including setup and assertions.

The 58,225-byte download matched the exact Review media ETag (`d9e13f9eae7001c8f689d5717fb53c0b947ca6e130bf76ec780912a8ce6c4834`). FFprobe measured 15.000 s, H.264 at 1080×1920 and 30 frames/s, and one intentionally silent stereo AAC stream starting at 0.000 s. The Daily assembly receipt retained its own distinct SHA-256 (`9d6e9b024b973ed6e237bbdace71dfed792c5b0825a068b4fbf64d95dd68261b`).

The Windows regression selection passed 31 API/media tests and eight browser tests (seven Creative Library regressions and the live template path). Type checking and the production frontend build passed. The native browser run finished uploading the synthetic fixtures before starting its CPU worker to avoid a SQLite writer collision during fixture upload.

## Reproduce

Run the API/media check with FFmpeg on the path used by Factory.

```powershell
$env:FACTORY_REQUIRE_FFMPEG = '1'
uv run pytest -q tests/test_daily_template_preflight.py
```

For the browser check, build `frontend/dist`, seed an isolated Factory data directory and start `factory serve`. Use a CPU worker against the same directory once the render request is queued. Set `BASE_URL` to the local server. Point `FACTORY_TEMPLATE_FIXTURE_DIR` at three own synthetic PNG files named `front.png`, `three_quarter.png` and `profile.png`. Set `FACTORY_TEMPLATE_EVIDENCE_DIR` to retain the preflight screenshot, Review screenshot, receipt and MP4. Optionally point `CHROMIUM_PATH` to an installed Edge or Chromium executable. From `frontend`, run `npx playwright test e2e/daily-template-preflight.spec.ts`. The browser test is opt-in because the standard Web CI fixture runs a NET worker. The Windows and Ubuntu backend matrix runs the actual CPU route with required FFmpeg.
