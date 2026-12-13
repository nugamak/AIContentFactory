# Daily banner layer frame preview

Daily's reference editor previews a newly attached PNG or the exact PNG from a restored cut. The frame slider and Play/Pause use the existing 15-second, 24 fps output clock. The preview uses the current edition's aspect ratio and the draft layer's width, timing and motion. The existing completed-cut player remains the way to view the composited scenes, captions and sound together.

A restored PNG is addressed by its original account, entry and completed job. The existing receipt binding and live source rights checks apply to the read. The response is private and uncached. The preview creates no job or stored artifact. Saving an edit and opening its master use the existing Daily and Review flow.

The frame-clock approach was checked against the standalone [motionmaxxing scheduler probe](https://github.com/nugamak/AIContentFactory/pull/226) and the [FableCut playback and timeline probe](https://github.com/nugamak/AIContentFactory/pull/229). Factory already defines the saved motion recipe and FFmpeg graph. The component uses that contract, native animation frames and existing styling. It adds no packages or third-party code.

## Windows evidence

Edge 159.0.4402.55 on Windows loaded the real built Factory UI from a localhost server with the isolated FFmpeg test database. The browser restored the saved layer, verified the PNG digest, played and paused the layer, sought to an earlier frame with the keyboard, sought across both temporal boundaries, and reloaded the page and restored the layer again. Requests to other origins were blocked by the test. The cut was square (480 × 480), and the rendered layer canvas measured 1:1.

The placement comparison uses normalized canvas coordinates, within 0.005 of the analytic top. Source PNG alpha is multiplied by the layer opacity. The export independently checks the resulting composited blue signal within 12 code values and detects the leading edge within two export pixels. Surrounding samples stay within five code values. Browser layer placement is evaluated separately from FFmpeg color and chroma subsampling.

| Frame | Browser top / height | Browser layer opacity | Export expected top, px | Control / export blue |
| --- | ---: | ---: | ---: | ---: |
| 95 | hidden | 0 | 60 | 31 / 31 |
| 96 | 0.12449 | 0 | 60 | 31 / 31 |
| 102 | 0.11924 | 0.50000 | 57 | 31 / 86 |
| 120 | 0.10374 | 1.00000 | 50 | 62 / 159 |
| 143 | 0.08376 | 0.08333 | 40 | 62 / 71 |
| 144 | hidden | 0 | 40 | 62 / 62 |
| 102, reverse seek | 0.11924 | 0.50000 | 57 | 31 / 86 |

The backend test also exercises a separate timed graphic at the real Daily and Review endpoints, rejects a banner request in a different account and verifies restored dimensions against the receipt. The animated fixture checks 360 frames, the original visual takes, reuse of the unaffected third segment, cancellation and recovery of a single completed export, and 705 identical audio packets including packet timestamps. Decoded PCM matched. Review created the matching master through its existing job.

| Artifact | SHA-256 |
| --- | --- |
| Source RGBA PNG | `6641dc4ec70cc06a6afefe62d353e7144940efad45ea97ef8c82555b29a4e365` |
| Saved cut MP4, read before and after the browser check | `b5f0dc557cab5bc3d4e935a6f8c0d6808d56b6911816f5b3dc81e9ace22df825` |
| Decoded PCM | `e59a68cd4cc8fe0cd295d0be42c2a604948901441a19e41be941139fead5e0a7` |
| Review master from the animated cut | `8de656e394f70aa643100be2bd8cd884173f5bbbed44f7e45cbb040158a6a001` |

## Reproduce

Run these in the Factory test environment, with `FACTORY_FFMPEG_DIR` pointing to the existing FFmpeg and ffprobe binaries and `FACTORY_REQUIRE_FFMPEG=1`. Set `--basetemp` to a new disposable directory.

```text
python -m pytest tests/test_daily_assembly.py -k "timed_partner_graphic_reaches_review_on_the_exact_licensed_cut or animated_banner_uses_saved_frames_and_recovers_one_exact_export" --basetemp <disposable-directory>
```

Build the UI with `npm run build` and run the clock tests with `npm run test:unit` in `frontend`. For the browser check, point `FACTORY_DATA_DIR` at `test_animated_banner_uses_save0/data` inside the disposable directory. Start `factory serve` on localhost with that database. Set `BASE_URL` to the server's 127.0.0.1 URL and optionally set `CHROMIUM_PATH` to installed Edge. Set `DAILY_BANNER_PREVIEW_FIXTURE` to a local JSON file with these keys.

| Key | Source |
| --- | --- |
| `slug` | `account_slug` in `animated.json` |
| `entry_id`, `dimensions` | Same keys in `animated.json` |
| `job_id` | `job` in `animation-evidence.json` |
| `png_sha256` | `partner_banner.sha256` in `animated.json` |
| `master_sha256` | `sha256` in `animated.json` for the downloadable Daily cut |

```text
node node_modules/@playwright/test/cli.js test --config playwright.review.config.ts review-e2e/daily-banner-preview.spec.ts
```

The browser test stores a local screenshot and measured frame record in its Playwright output directory. It requires the isolated rendered fixture and skips on runs without it. The API check belongs to ordinary pytest. The frontend clock check runs in the local npm test suite.
