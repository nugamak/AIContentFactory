# Edit a completed Factory cut

Install the optional dependency, then export a finished Daily reference cut. The source directory contains the original receipt and MP4 written by Factory. The destination directory must exist. Choose a new output filename.

```text
uv sync --locked --extra editing
uv run --extra editing factory export-timeline --cut new-export/cut --out daily.otioz
```

The self-contained OTIOZ contains `content.otio`, a video-only MP4, an audio-only M4A and the OTIO bundle version. An editor supporting OTIO can use the extracted timeline with the adjacent `media` directory. Each original shot is a named clip with its original frame range on the picture track. A separate continuous audio clip spans the program. This permits moving picture edits while preserving narration. Shot effects applied to the master are baked in. Source art layers and individual voices in a finished mix cannot be recovered from these inputs.

The exporter checks the media digest, frame rate, decoded frame count, dimensions, start times, audio duration and contiguous shot coverage. It copies encoded picture and sound into their separate containers and publishes the completed bundle exclusively. This is a local handoff for an already exported file. It requires no database, GPU, external service or new model. The originating cut's existing use restrictions still apply. The master digest is carried inside the timeline. [Source provenance and notices](PRODUCT_PRIORITIES.md#selected-source-audits)

## Verification on a finished spoken cut

The source was the Factory camera-move Daily test cut with narration, at 480 × 480, 24 fps and 15 seconds. The bundle reopened using the official reader, with both relative media references resolving after extraction. The first shot used 312 frames and the second used 48. A second edit moved the two-second shot to the opening, kept the voiceover in place and rendered the result as H.264/AAC MP4. FFmpeg decoded both outputs. All 360 picture frames matched the requested reordered sequence by frame digest and the complete decoded PCM audio matched byte for byte. This verifies portable timeline semantics. Import in a named desktop NLE still needs an interactive check.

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
## Desktop editor qualification, December 4

The Windows workstation has After Effects 2022. The installed application and plugin inventory yielded no OTIO importer; checks of PATH, Program Files and application registrations found no Kdenlive, Resolve, Shotcut, OpenShot, Premiere or Blender editor. The isolated Ubuntu WSL distribution also has none of the checked editor commands. Desktop timeline import, automatic media relinking, trimming and export through a desktop editor remain unverified. The existing adapter round trip resolved the packaged relative media, decoded clip boundaries and verified a reordered export with its continuous mix. Each video clip refers to a range of the finished picture master; the audio track contains one shared final mix. Captions baked into the picture travel with it. Separate source layers and editable dialogue stems remain backlog items.
