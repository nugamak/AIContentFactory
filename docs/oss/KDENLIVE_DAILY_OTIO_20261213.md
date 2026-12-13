# Kdenlive interoperability with Daily source audio

**Decision: TEST_FIRST.** Blender remains the qualified desktop editor for the existing Daily OTIOZ. Windows Kdenlive 26.08.3 opens the extracted OTIO and can edit its source audio, but it does not preserve the Factory picture edit in the current one-file representation. A separate example with one video file per shot preserves the control picture and both audio tracks. This example has not been added to Factory.

## Source and runtime scope

The [KDE mirror](https://github.com/KDE/kdenlive) has GitHub ID 42723268. The signed `v26.08.3` tag object `11f0d694c3f939b36def039c5c004a7ffd9158b9` points to `73f290d57a9ec01d5b6513f644f631d9eac4923a`. The [stable standalone Windows package](https://download.kde.org/stable/kdenlive/26.08/windows/kdenlive-26.08.3_standalone.exe.sha256) matched KDE's SHA-256 `a25427b1dff2c17e3b0386e991bb1a719382bb3176d1a90e441cdaeb6e0a967d`. The 134,691,276-byte archive is unsigned in Windows. It was extracted to an isolated directory and run with separate settings. The test used the editor, its native project, MLT and its normal H.264/AAC render. The [official requirements](https://docs.kdenlive.org/en/getting_started/installation.html) describe Windows 10 or later and 4 GB RAM for SD. This fixture used Windows, local CPU decoding and encoding, and no models, add-ons or vendor assets.

The [importer](https://github.com/KDE/kdenlive/blob/73f290d57a9ec01d5b6513f644f631d9eac4923a/src/otio/otioimport.cpp) resolves references, selects the video profile and inserts, resizes and slips each OTIO clip. The [format probe](https://github.com/KDE/kdenlive/blob/73f290d57a9ec01d5b6513f644f631d9eac4923a/src/otio/otioutil.cpp#L97-L108) passes local-encoded paths to FFmpeg on Windows. The direct role of local encoding and the editor's clip-slip behavior were inspected in source. Neither was patched or tested independently. The [exporter](https://github.com/KDE/kdenlive/blob/73f290d57a9ec01d5b6513f644f631d9eac4923a/src/otio/otioexport.cpp) was inspected only. The runtime workflow saved a native project and exported MP4. The importer carries GPL-3.0-only or the KDE-accepted GPL designation. The local editor is a separate tool. Factory ships no Kdenlive source, assets or binary. [Pinned license](https://github.com/KDE/kdenlive/blob/73f290d57a9ec01d5b6513f644f631d9eac4923a/COPYING)

## Actual Windows edit and export

The [Factory fixture](../../tests/test_creative_reference_cut.py) creates three five-second shots (red, green and blue), a three-second narration, and a 1.37-second dialogue. Factory's real completed Daily endpoint downloaded the archive with one silent picture and two waveform files. The archive SHA-256 was `47321e0eb95be33ee0ad1c4691d5fdd0c61836d1defd2bb926993cbe792e3d69`. After unpacking, the extracted folder was moved so the starting path no longer existed. Factory's relink command wrote a new OTIO in the moved directory. Kdenlive loaded the picture and both WAVs in the UI and saved a native project.

The editor started at frame 120 for dialogue. Edit Duration moved only the dialogue to frame 144, with duration 33 frames. Narration stayed at frames 0–72. Rendering both saved projects reopened them from disk. Both renders contain one stereo audio mix, and the input picture contains only video. At 48 kHz, the float PCM output had 720,864 samples per channel, including 18 ms beyond the 15 s picture. The 20 ms RMS windows below use a 0.02 threshold, so the final active window can extend a few milliseconds past the audible interval. The mean level for dialogue was 0.13668 both times and the unedited narrator was 0.13721. The earlier dialogue position became silent.

| Source or export | Picture | Frame 240 center RGB | Active audio windows |
| --- | --- | --- | --- |
| Factory picture | 480 × 480 at 24 fps | 43, 49, 220 | None |
| Original OTIO through a path with Cyrillic | 1920 × 1080 at 24 fps | 207, 20, 34 | 0–3 s and 5–6.38 s |
| Kdenlive edit through a path with Cyrillic | 1920 × 1080 at 24 fps | 207, 20, 34 | 0–3 s and 6–7.38 s |
| Same original archive unpacked to ASCII | 480 × 480 at 24 fps | 223, 40, 31 | 0–3 s and 5–6.38 s |
| Standalone ASCII prototype using three picture files | 480 × 480 at 24 fps | 43, 49, 220 | 0–3 s and 5–6.38 s |

Both original imports saved their third five-second clip with source in 0 instead of 10 seconds, although the OTIO source ranges and timeline were 0, 5 and 10 seconds. The center of frame 240 changed from blue to red in the exports. The ASCII path restored the square profile but kept this source-range failure. In the segmented prototype, FFmpeg stream-copied at the existing keyframes at 0, 5 and 10 seconds. Each asset contained 120 frames, and the ordered SHA-256 of all 360 decoded frames before the editor matched the original picture. The resulting 480-square Kdenlive render retained the red, green and blue boundaries. Its decoded audio hash matched both unedited imports. This trial uses one synthetic source and one Kdenlive release. A production format would need to prove segment availability or keyframe alignment for supported saved versions and verify behavior after relocation, including non-ASCII paths.

[Exact video and audio receipts](KDENLIVE_DAILY_OTIO_RESULTS_20261213.json)

## Reproduce

Use the Factory editing extra with OpenTimelineIO 0.18.1, the existing FFmpeg path and a new temporary directory.

```text
python -m pytest tests/test_creative_reference_cut.py -k test_portable_edit_project_downloads_original_tracks_and_relinks_moved_media --basetemp DISPOSABLE
factory unpack-timeline --bundle BUNDLE --out DESTINATION
factory relink-timeline --timeline MOVED/project/edit.otio --out MOVED/project/relinked.otio
```

The test writes `transported.otioz` under its temporary child directory. Import the verified `edit.otio` or `relinked.otio` through **File → OpenTimelineIO Import**. Save a native project. Use **Edit Duration** on the dialogue track and set Position to `00:00:06:00` before saving the second version. Render the original and the edited project with Kdenlive's normal MP4 preset or the desktop binary's `--render NATIVE.kdenlive OUTPUT.mp4`.

The isolated prototype uses only the control source with documented keyframes. Copy the following commands in the directory containing the unpacked project. The final script command writes a distinct OTIO using the three separate stream-copied files and the two original WAVs.

```text
mkdir segments
ffmpeg -v error -i media/picture.mp4 -map 0:v:0 -c copy -f segment -segment_times 5,10 -reset_timestamps 1 segments/shot-%02d.mp4
python PATH_TO_REPO/tools/oss-probes/kdenlive_otio_segments.py .
python PATH_TO_REPO/tools/oss-probes/kdenlive_otio_compare.py FFMPEG FFPROBE media/picture.mp4 BASELINE.mp4 EDITED.mp4 SEGMENTED.mp4
```
