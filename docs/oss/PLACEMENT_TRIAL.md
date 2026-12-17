# A two-second break in one Daily master

**Existing behavior.** [Reference cut](../../factory/backend/creative/reference_cut.py) can composite a timed partner PNG, including its saved motion and color recipe. The Daily source in this trial uses a version 1 [whole composition](../../factory/backend/review/editdoc.py). Its 0–15 s source is frozen. [Review](../../factory/backend/review/service.py) rejects edits to this kind. An extra two seconds cannot be expressed as a new position of that PNG. Do not patch this master's duration or reuse its Review decision.

**Trial only.** Three offline FFmpeg controls on Windows. The source is an actual 1080 × 1920 Daily → Review MP4 opened in Edge from a local source build on [#289](https://github.com/nugamak/AIContentFactory/pull/289) with an experimental three-shot illustration brief. Account and IDs belong to an isolated test database. The source, made from owned artwork with local Denis dialogue, has baked-in captions. The test spot is an animated Inter CTA on the original drawing with a generated two-channel tone. This measures timing and levels, without a commercial ad, commissioned voice or external service. No upload, approval, installed-app run or new product renderer.

## Reproduce

Use the controlled fixture or your own **local** 15 s 1080 × 1920 BT.709 30 fps movie with three five-second spoken scenes, silence across 5 s, and one 48 kHz stereo AAC track. Supply an owned vertical PNG and a new directory. This is a fixed fixture generator with no arbitrary timeline support. Check the word and caption boundaries before using it. The probe never submits a job.

From the repository root with FFmpeg and ffprobe on PATH, run the following in a pre-existing Python 3.11 analysis environment with NumPy. The optional analyzer used NumPy 2.4.6. Nothing is added to the application dependencies.

~~~powershell
python tools/oss-probes/placement_trial.py demo.mp4 cup.png factory/backend/review/fonts/inter-4.1/Inter-Regular.ttf breaks
python tools/oss-probes/placement_check.py demo.mp4 breaks
python tools/oss-probes/placement_controls.py
~~~

Both commands accept an absolute `--ffmpeg` path. The checker also accepts `--ffprobe`. Use a build with drawtext, libx264 and ebur128. The Windows run used 9.0.2-essentials_build-www.gyan.dev. Encode hashes can change across builds. [Machine-readable evidence](PLACEMENT_TRIAL.json) gives the exact input Review item, edit, master digest, fixture hashes and measurements.

## Time map and controls

For the mid-roll keep frames [0,150), insert [150,210), then resume the old frame 150 at 210. Insert silence or the ad's own stereo track, with 960-sample fades on that track only. Keep original PCM [0,240000) and [240000,720000). The end-card case appends the same moving CTA without its tone at frame 450. Trim each decoded track by samples. Encode exactly one new AAC stream. No speed change, no voice ducking. AV sync here means preserving the original relative timing.

All three files have 510 contiguous display timestamps, 17.000 s, one stereo audio stream, presentation start 0 and audio end 816000/48000. Initial AAC packet PTS is −1024 on the source and all outputs. Decode through the MP4 edit list and ignore only final padding shorter than 1024 samples. Packet identity is not expected after re-encoding. Removing the inserted interval in measurement space gives **0 samples** of peak cross-correlation lag for all nine line comparisons.

| Fixture | Integrated LUFS | True peak dBTP | Minimum line SNR dB | Worst join step dBFS | Worst frame / caption band MAE |
|---|---:|---:|---:|---:|---:|
| Original | −15.9 | −3.5 | — | — | — |
| Mid, silent | −15.9 | −3.5 | 52.74 | −73.55 | 0.163 / 0.205 |
| Mid, own sound | −17.0 | −3.5 | 52.27 | −61.07 | 0.163 / 0.205 |
| End CTA | −15.9 | −3.5 | 64.74 | < −150 | 0.157 / 0.198 |

- The 200 ms source guard at 5 s peaked at −69.905 dBFS. The tones retain 440 Hz left and 550 Hz right. Spot loudness was −26.3 LUFS, deliberately quieter than speech. A paid spoken insert would need its own mix trial.
- Fixture diagnostics use a window of ±5 ms around each join, a −40 dBFS step ceiling, ±1 sample lag, 20 dB SNR floor, integrated difference within 2 LU and peak below 0 dBTP. Those are local regression criteria. They cannot rule out every click, word cut or perceptual defect. Negative controls include a one-frame delay and 100 ms of dropped signal.
- Compare all decoded frames against the original and the MOV under this time map at 144 × 256 luma, including caption rows [191,236). Tolerance 3 code values of mean absolute error per frame or strip allows for AVC quantization. Sampled frames 149, 150, 209, 210 and 246 also show the moving card and the subsequent line at the expected time. No editable subtitle track, OCR or universal speech detector was tested.

## Decision for the integrator

Keep the existing static and animated PNG path. Four existing Windows tests in [test_daily_assembly.py](../../tests/test_daily_assembly.py) passed, covering timed graphics, recovery of the saved animation, HD color with legacy preservation and explicit BT.601. Run with `FACTORY_REQUIRE_FFMPEG=1` and pytest -k "timed_partner_graphic or animated_banner or hd_banner_recipe".

**TEST FIRST for moving inserts.** Before product adoption, try a spoken sponsor clip at an approved gap and a negative case with a word across the boundary. Require an explicit gap or reject placement, preserve the original master, retime separate cues and create a distinct assembly receipt, edit and Review master. Require listening to the last and first words and both joins. Reuse the existing worker. No change to scheduling, payments or publishing.

Commercial packaging remains separate. These scripts use the owner's test media, the shipped [Inter license](../../factory/backend/review/fonts/inter-4.1/LICENSE.txt) and a locally provisioned FFmpeg CLI. The tested build enables GPL, version3 and libx264. If conveying that binary, include applicable notices, the GPL text and a compliant corresponding-source path covering the build and linked GPL components. Verify the actual release binary and codec terms independently. See [FFmpeg licensing](https://ffmpeg.org/legal.html), [GPLv3 §6](https://www.gnu.org/licenses/gpl-3.0.en.html#section6) and [OFL 1.1](https://openfontlicense.org/open-font-license-official-text/). No binaries, fonts, model weights, licensed customer files or external templates are added here.
