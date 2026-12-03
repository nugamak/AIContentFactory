# Local OpenEdit finishing in Review

OpenEdit is an optional caption renderer for transcript-backed clips of up to 30 seconds. It uses the existing 1080×1920, 30 fps approval-master profile. The existing framing selector controls fill or crop. Factory checks picture, audio, and duration with the ordinary approval QA after OpenEdit has rendered the overlay. It keeps the audio from the original FFmpeg cut.

## Prepare a local runtime

Provide an already reviewed and unpacked `@veedstudio/openedit-cli@0.11.2` package directory with its dependencies, package metadata, Apache-2.0 LICENSE and VEED NOTICE. Supply installed Node, Chrome or Chrome Headless Shell, and the same approved FFmpeg and ffprobe used by Factory. If Linux Chrome needs private support libraries, provide a dedicated directory containing the reviewed files. No files are downloaded by Factory.

From the project directory, create a runtime manifest outside the code and media trees.

```text
python -m factory.backend.review.openedit_manifest --output /absolute/path/openedit.json --node /absolute/path/node --chrome /absolute/path/chrome --package /absolute/path/openedit-package
```

Add `--libraries /absolute/path/lib` only for a separately reviewed Linux library directory. Set `FACTORY_OPENEDIT_MANIFEST` to the manifest's absolute path for both the application and its CPU worker. Keep the manifest and runtime read-only for the worker account. Generate a new manifest after a runtime change. FFmpeg and ffprobe retain their normal independent binary check. Bundling Chromium, FFmpeg or codecs is a separate distribution decision.

## Use it

Enable captions in Review, then enable OpenEdit and select a caption style, quality and platform safe zone. Factory uses conservative caption placement for YouTube Shorts, Instagram Reels or TikTok. Confirm the area's fit in the rendered master. Aspect ratio remains vertical 9:16. The preset does not infer a subject or change the source transcript.

Save a new edit version. Factory freezes the selected options, runtime manifest SHA and current OWN or LICENSED source rights version with the existing source and transcript bindings. Request the master when ready. The one CPU worker handles the job under the existing lease and cancellation fence, with per-attempt scratch space and bounded rendering. Review the rendered master before approval. Publishing eligibility uses that version, artifact and SHA. An older version keeps its history but does not confer approval on another master. To revert, save a new edit with OpenEdit disabled.

## Download captions from a saved version

Open the clip in Review. In **Version history**, choose **Download subtitles (SRT)** on the version you want. Save a new version first to include a draft correction. A captioned version can be exported before rendering and after a later edit or an application restart. The filename includes the version number and ID.

The timestamps start at the cut. For ordinary captions, the lines and their times match the FFmpeg overlay up to the clip endpoint. For OpenEdit, the file has one cue per timed word supplied to the renderer. SRT carries the text and timing. Use the rendered video to retain the font, layout and animation. [Real clip acceptance](oss/EDIT_COMPONENT_REFRESH.md#download-a-reviewed-tavi-excerpt)

## Offline execution

OpenEdit runs the two allowlisted local commands for caption generation and render against a Factory-owned HTML template and a dedicated attempt directory. Provider configuration and credentials are excluded from the child environment. The process uses explicitly configured binaries, a throwaway browser profile and a dead external proxy. Deployments requiring hard egress isolation should enforce the same OS network policy used in the Ubuntu acceptance run. Factory's standard FFmpeg captions remain available if the optional runtime is absent.
