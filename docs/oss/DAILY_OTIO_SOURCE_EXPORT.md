# Daily OTIOZ with original audio

Daily's opt-in original-audio OTIOZ uses the same completed assembly, account scope, current grants and source verification as the original-WAV ZIP. The [previous desktop qualification](https://github.com/nugamak/AIContentFactory/pull/165) established the source-only and mute controls. This change uses the locked OpenTimelineIO 0.18.1 library, the existing FFmpeg stream-copy path and the existing download UI. The editing extra enables the button for a completed assembly with source audio. The standard mix-only command and ZIP remain available.

The transfer archive uses relative member references. Unpacking at the destination verifies its manifest and writes editor-ready absolute links. If a folder moves again, relink a timeline beside its manifest to a new OTIO file. The command uses only media in that folder with matching SHA-256 values. It preserves saved positions and source ranges, including positions edited in a desktop application.

## Live Windows verification

The test ran against a real Factory server and downloaded the OTIOZ from Daily in Edge. Blender 5.3.0 build `02f0899d78e3` opened the relocated archive via the product's unpack command. The source scene had a 3 s narration and a 1.37 s dialogue, with synthetic PCM for timing measurements.

| Check | Result |
|---|---|
| Downloaded Daily master SHA-256 | `6199282d155a54185709cb2bb70800d49bce91dd5ac5bc093fb843fd6a42c7ba` |
| Downloaded OTIOZ SHA-256 | `9030b15762d08c5d7387f7ad204adf2405ed08473511b7de45c725591f077475` |
| Encoded picture stream SHA-256 in both the master and the OTIOZ picture | `175a77b99ff3950697f045be00762c3f6eb68dbaf06d1dad5e1ee542b79aedf9` |
| Separate audio | The only audio assets were the original narration and dialogue WAVs. The picture member had one video stream. The moved line was audible in its new range, and the former range at 5.2–5.8 s was silent. |
| Fractional duration | OTIO preserved 21,920 samples at 16 kHz, exactly 1.37 s. Blender displayed 33 frames, 1.375 s at 24 fps. |
| Edit and reopen | Narration stayed at frames 0–72. Moving the dialogue from 120–153 to 144–177 changed only its start position. The stored WAV hashes matched in the moved project. |
| OTIO re-export and relink | After moving the `.blend` project, Factory relinked the native editor OTIO to its present media. Blender reopened both tracks at the saved positions. Decoded PCM before relocation, after reopening the native project and after the OTIO relink had the same SHA-256 `10091155a4eff3bcea1e2c3f4df92f2f1fbe6238112697f26645f6fcfaab5e01`. |

This is an editing handoff with the original recordings before the Factory mix. Editing and reimporting on the desktop leave the saved Daily assembly and its Review decision intact.


## Optional video per shot

A completed Daily edit with original WAVs also offers **Download OTIOZ with a video per shot**. The ordinary source-audio OTIOZ keeps one picture file with source in-points. The new opt-in layout uses one silent MP4 per scene at source frame zero. It retains the separate WAVs at their original offsets and is bound to the same completed Daily job and saved cut digest. The archive uses a version-two media manifest. Existing unpacking and relinking check its exact video and audio members and digests. Both source-audio layouts retain the existing permission checks and the completed Review handoff.

The export uses the receipt's FINAL-frame boundaries and the existing OpenTimelineIO and FFmpeg binaries. Each shot must begin at a video keyframe. The export validates the ordered video packet hashes and exact normalized presentation times after stream copy. Negative H.264 decode timestamps are retained so the muxer does not shift presentation of the opening shot. If the copy cannot match the saved boundaries, Daily offers the ordinary download. No new render job or approval is created. The [source trial](https://github.com/nugamak/AIContentFactory/pull/238) establishes the import issue and the reason to use the separate files.

### Native Windows acceptance

Edge downloaded a 158,883-byte archive from a completed three-shot edit. The original aggregation retained SHA-256 `6199282d155a54185709cb2bb70800d49bce91dd5ac5bc093fb843fd6a42c7ba` before and after the download. The archive SHA-256 was `ff438337c77bea766b9d855f40e7c41df2e60a320942f1e7928a5e37cb6f968e`. The app's unpack and relink commands prepared it after a directory move. Kdenlive 26.08.3 imported all three MP4s and both original WAVs from that directory, saved a native project and reopened it for the regular MP4 render. Each scene used a distinct source and 120 frames at 24 fps. Frames 118/120 and 239/240 showed the intended red/green and green/blue transitions. The 480 × 480, 15-second video rendered to SHA-256 `d2f3ea13f55b3e00847b0ff968511cc29c12c3bb33a8017f01012436bef80a2a`. Its single stereo AAC mix decoded to PCM SHA-256 `062c0b8d5cb823f1b06f3b45c60703fb9deff23e6f0c59458c625f3f61cd8c4b`. The 20 ms RMS windows found the narrator at 0–3 s and the dialogue at 5–6.38 s. Audio stream duration was 15.018 s due to the export's AAC tail.

### Desktop transfer

On Windows, download the **video per shot** OTIOZ in Daily. In the studio window opened by Factory.exe choose **Перенос монтажа · OTIOZ**.

- Use **Распаковать OTIOZ** and pick the archive and an existing parent directory. The studio creates a new subdirectory containing `project/edit.otio` and its media. Choose **Открыть папку** to view the result.
- **Перенести копию** writes the active timeline and verified manifest media to a new folder. It leaves the original and unrelated editor files alone. Keep the whole project directory when moving it manually.
- After a manual move or an editor re-export, choose **Перепривязать OTIO** and select the desired .otio file beside factory-media.json and media. Use the newly named OTIO that appears in the window. Neither the old timeline nor a previous repair is overwritten.
- Match the displayed profile in Kdenlive. Select **Сверить MP4** to compare the exported MP4 with the project pictures. Matching the profile does not validate sound or scene identity. The comparison does not import the export into Review.

The original-audio layouts support these actions. Mix-only archives without the verified media manifest support extraction only. This local workflow needs the editing extra and FFprobe bundled with the Windows kit. No browser API accepts paths.

### Check the Kdenlive profile before and after the edit

1. Prefer the per-shot download for Kdenlive. Run `factory unpack-timeline --bundle episode.otioz --out "Daily edit"`. After moving the extracted directory, run `factory relink-timeline --timeline "Daily edit/project/edit.otio" --out "Daily edit/project/moved.otio"` at its new location. Choose an unused output name.
2. Run `factory check-timeline-profile --project "Daily edit/project"`. Use the directory containing `factory-media.json`. The command verifies all original files by digest and reads the picture profile with the configured FFprobe. Both original-audio layouts are supported. The mix-only export lacks this manifest.
3. Use **File → OpenTimelineIO Import** on the current OTIO. Compare **Project Settings** with the reported dimensions, frame rate, progressive scan and square pixels. If needed, select or create the matching profile in the editor. Save a new project and reopen it. Check the first and last frame of each scene, particularly when several clips use the same picture file. Listen to the narration and dialogue without adding a second mix.
4. Render an MP4 at the project size and run `factory check-timeline-profile --project "Daily edit/project" --render "episode.mp4"`. A mismatch reports both profiles and exits 1. Also check custom export scaling. Re-export to another filename after correction. The command never changes the edit, editor settings, approvals or media.

The check compares coded size and exact nominal and average rates reported by FFprobe. It requires one unrotated progressive square-pixel video. Unsupported or incomplete profiles fail the check. It does not inspect native project XML, verify each frame timestamp, scene identity or sound, or grant Review approval.

**Windows control, Kdenlive 26.08.3.** A new import from a Cyrillic folder with spaces selected 1920×1080 at 24 fps for 480×480 at 24 fps. The cause was not isolated to the path. Changing only the XML profile while leaving the HD document preset still produced HD. Matching both restored the earlier square MP4 digest. Do not rely on an ASCII path or edit XML to fix the preset.

The same native per-shot project rendered identically from ASCII and Cyrillic folders, including after a one-second non-ripple trim of the second shot. All 11 controls had identical decoded stereo PCM. The old shared-picture control still repeated frames 0–119 in place of 240–359 even in a matching square render. Of 11 saved MP4s, the profile check reported four HD mismatches and seven square matches, including that wrong-shot control. This is a synthetic test on one machine.

To repeat the product workflow, run the existing `test_portable_edit_project_downloads_original_tracks_and_relinks_moved_media` with FFmpeg and the editing extra. Open the isolated database in the local server, expand the completed Daily assembly, download the optional archive and check its version and manifest. Run `factory unpack-timeline`, move the folder, run `factory relink-timeline` and import the relinked OTIO in the desktop editor. The existing bilingual browser test checks the buttons, fallback and absence of writes. This acceptance covers synthetic original media and the tested Kdenlive release.
