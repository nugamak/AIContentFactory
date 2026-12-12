# Edit a completed Factory cut

Install the optional dependency, then export a finished Daily reference cut. The source directory contains the original receipt and MP4 written by Factory. The destination directory must exist. Choose a new output filename.

```text
uv sync --locked --extra editing
uv run --extra editing factory export-timeline --cut new-export/cut --out daily.otioz
```

The self-contained OTIOZ contains `content.otio`, a video-only MP4, an audio-only M4A and the OTIO bundle version. An editor supporting OTIO can use the extracted timeline with the adjacent `media` directory. Each original shot is a named clip with its original frame range on the picture track. A separate continuous audio clip spans the program. This permits moving picture edits while preserving narration. Shot effects applied to the master are baked in. Source art layers and individual voices in a finished mix cannot be recovered from these inputs.

The exporter checks the media digest, frame rate, decoded frame count, dimensions, start times, audio duration and contiguous shot coverage. It copies encoded picture and sound into their separate containers and publishes the completed bundle exclusively. This is a local handoff for an already exported file. It requires no database, GPU, external service or new model. The originating cut's existing use restrictions still apply. The master digest is carried inside the timeline. [Source provenance and notices](PRODUCT_PRIORITIES.md#selected-source-audits)

## Verification on a finished spoken cut

The source was the Factory camera-move Daily test cut with narration, at 480 × 480, 24 fps and 15 seconds. The bundle reopened using the official reader, with both relative media references resolving after extraction. The first shot used 312 frames and the second used 48. A second edit moved the two-second shot to the opening, kept the voiceover in place and rendered the result as H.264/AAC MP4. FFmpeg decoded both outputs. All 360 picture frames matched the requested reordered sequence by frame digest and the complete decoded PCM audio matched byte for byte. This verifies portable timeline semantics. The native Blender check below builds on this adapter comparison.

| Artifact | SHA-256 |
|---|---|
| Factory source MP4 | `926a1c505de55e066feca27f869738bc4394b41a2b0b3e343f2c7faa7748df49` |
| Tested OTIOZ | `c83e58fd0be9bee82f5483fb24be9605306b0e45fa28882fcecb4fb57d3c6968` |
| Reordered MP4 | `dd982f4f97c6ac3b2eacb884ab1043c8bfd887157cbab182e7dd99cbffbe6d47` |
| Decoded audio from either MP4 | `796ea22c6f8a4e75d147be998b70300ecff714a9e4fbaee8e404b5b1c256b634` |

The cross-platform regression also creates a fresh three-shot cut through the Factory production workflow, exports and reads the bundle, and checks clip ranges, portable media, refusal to overwrite, an inconsistent FPS, missing first shot and tampered master digest. Run it with the optional extra and the configured FFmpeg directory.

```text
uv run --locked --extra editing pytest -q tests/test_creative_reference_cut.py -k portable_edit_project
```

## Download a cut from Daily

On a completed Daily assembly choose **Download editing source bundle (ZIP)**. Extract the two files into one directory and pass that directory to `factory export-timeline --cut DIRECTORY --out daily.otioz` with the editing extra installed. The MP4 and receipt have the names the exporter expects. The download checks the account, completed job, current reference permissions and master hash. It preserves the rendered bytes and the existing Review decision.

## Desktop editor qualification

### Daily download with original audio

With the editing extra installed in the Factory server environment, a completed Daily assembly with recorded audio offers **Download OTIOZ with separate audio tracks**. The project includes the video stream from the chosen master and its original authorized narration and dialogue WAVs. Dialogue tracks start at their saved scene offsets. The source-only project contains separate tracks without the finished audio mix. Use the existing mix-only export as a listening reference. The visible video uses the finished picture with its applied effects.

Move the OTIOZ archive to the destination and run the existing `unpack-timeline` command below. For an original-audio bundle, it verifies the media digests and creates `project/edit.otio` and `project/factory-media.json` beside the media. Open `edit.otio` in the desktop editor. If the unpacked project moves again, keep the manifest, timeline and media together. Relink the original timeline or a revised OTIO exported into that same directory.

```text
uv run --locked --extra editing factory relink-timeline --timeline moved/project/edit.otio --out moved/project/relinked.otio
```

The relink command writes a new timeline, checks the corresponding files in the local `media` directory and preserves the editor's clip positions. See the [product verification](DAILY_OTIO_SOURCE_EXPORT.md) for native Blender behavior and the fractional-duration measurement.

### Prepare a project for Blender

Factory can prepare a local editing copy on the workstation receiving the bundle. This command extracts the two media files and writes `project/edit.otio` with their absolute local paths and an explicit program start at the timeline rate. Run it at the final destination. Keep the original OTIOZ for transport to another computer. For a Factory Daily editing bundle, the combined expanded picture and audio may occupy up to 256 MiB. The importer checks their declared sizes before extraction and enforces the same shared limit while copying. An over-limit import leaves the destination available for another project.

```text
uv run --extra editing factory unpack-timeline --bundle daily.otioz --out daily-edit
```

The [portable Blender 5.3.0 desktop release](https://download.blender.org/release/Blender5.3/) imported the resulting OTIO using its native Video Sequencer operator. The archive was checked against Blender's release SHA-256. A direct import of the raw bundled JSON retained unresolved working-directory-relative paths. The prepared OTIO resolved both media files when Blender started in a different directory. Blender also fitted the imported picture to its default canvas at 2.25×. For this 480 × 480 source, set the output to 480 × 480 and the two movie strips' transform scales to 1.0. Use the actual source dimensions for other cuts. [Blender OTIO import](https://docs.blender.org/manual/en/latest/video_editing/interchange/opentimelineio.html)

The editor imported picture ranges 0–311 and 312–359 with one continuous audio strip. The qualification moved the 48-frame shot to the opening, kept both clips on one picture channel, saved the native .blend with relative media links, reopened it and rendered H.264/AAC using Blender. FFmpeg compared all 360 exported frames with the lossless reference order. Mean SSIM was 0.998038 and the lowest frame was 0.996154. The 15-second program audio had zero measured lag and 0.999996 correlation at 16 kHz. Blender's AAC stream included an additional 18 ms of trailing audio. The project still contains picture ranges from the finished master and one mixed audio track. Source layers and separate dialogue stems remain future work.

The [native project receipt and decoded measurements](BLENDER_DAILY_RESULT.json) record pre/post ranges, source hashes and stream properties. The test used the desktop application's background mode. To reproduce using the original 13-second plus 2-second spoken fixture, run its [Blender qualification script](../../tools/oss-probes/blender_daily_roundtrip.py) on a fresh unpack:

```text
blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python tools/oss-probes/blender_daily_roundtrip.py -- daily-edit/project/edit.otio
python tools/oss-probes/measure_blender_timeline.py daily-edit/project --ffmpeg PATH_TO_FFMPEG
```

The [separate audio qualification](OTIO_AUDIO_TRACKS.md) covers original narration and dialogue from a saved Daily assembly. It verifies source-only playback, the muted mix control, native project relocation and a hash-verified OTIO round trip through Blender.
