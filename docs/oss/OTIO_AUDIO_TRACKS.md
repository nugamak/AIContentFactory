# Separate Daily audio tracks in a moved desktop edit

The qualification reuses Factory's existing picture/mix export, the original-audio ZIP from [PR #162](https://github.com/nugamak/AIContentFactory/pull/162), OpenTimelineIO 0.18.1 and Blender's native Video Sequencer. The fixture has three five-second picture segments, stereo narration at 0–3 s and mono dialogue at 5–7 s. Both WAVs use locally generated signals. The export validates their digests, sample facts and original positions against the saved manifest. Original Factory mix and source-track projects are separate. The source-track project contains video-only picture, so activating the original WAVs cannot also activate the baked mix.

## Source and runtime

- **SOURCE_REVIEWED**. OpenTimelineIO's [OTIOZ adapter](https://github.com/AcademySoftwareFoundation/OpenTimelineIO/blob/44236713c1db295a6ffc66189ae98dbdfd0cb9c4/src/py-opentimelineio/opentimelineio/adapters/otioz.py) packages media and rewrites references. Factory already uses this Apache-2.0 library. The probe represents each source on its own audio track with a gap and a sample-rate source range.
- **SOURCE_REVIEWED**. Blender 5.3.0 build `02f0899d78e374b63e7181d9061e1f7ab03419cc` sets channel mute from OTIO track `enabled`. The exporter constructs external media references from its strip directory and filename. Blender ran as the standalone GPL desktop app in background mode. Factory ships no Blender code with this probe. [Native importer](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/io/otio/importer/otio_import.cc) · [Native exporter](https://github.com/blender/blender/blob/02f0899d78e374b63e7181d9061e1f7ab03419cc/source/blender/io/otio/exporter/otio_export.cc)
- **RUNTIME_TESTED**. Portable Windows Blender build archive SHA-256 `3ac567a63d59d9934f7b9213bfb27ba05760e1fb366f8f55c381573ec3eabfa8`. All tests used the same saved assembly. Analysis uses PCM and FFmpeg stream probes. [Release packages](https://download.blender.org/release/Blender5.3/) · [Numeric receipt](OTIO_AUDIO_TRACKS_RESULTS.json)

## Results

| Check | Observed result |
|---|---|
| Transport OTIOZ | Moved the archive directory and opened it at the receiving path using OpenTimelineIO. All archived media matched their digests. Native Blender import of the raw relative JSON produced unresolved media. Preparing absolute links at the destination resolved every clip and preserved all ranges. |
| Edit and move native project | Moved only dialogue one second later in Blender. Narration stayed at frames 0–72, dialogue moved from 120–168 to 144–192, and picture stayed at 0–360 at 24 fps. Ranges exclude their end. Moved the saved `.blend` with its media into a different directory and reopened it in a fresh Blender process. Every path resolved to the moved directory, and the edited PCM was byte-identical before and after the move. |
| Editor OTIO round trip | The native OTIO export from the moved `.blend` retained stale absolute paths for both sounds. It retained the edited timing. Rebinding the two WAVs and the picture by validated digest, then packaging and moving an OTIOZ, resolved all paths at the new location. Blender re-import preserved the edited ranges and the same PCM. |
| Duplicate-audio control | Blender honored the disabled mix control on its channel. Its decoded PCM was identical to the project containing only sources. Forcing the program mix on raised narration's left channel by 4.176 dB and dialogue by 6.020 dB. The edited MP4 was silent where the old line used to start, and the moved line played at its new position. |
| Export | Blender produced 360 frames in 15 seconds at 24 fps and 48 kHz stereo AAC. The audio container reports 18 ms of trailing AAC duration. The PCM mixer reports 128 extra samples per channel. The stereo source material stayed stereo. Picture remains divided into the original three segments with graphics baked in. |

Use the source-only composition for an editable handoff. Keep the existing mix-only project as a reference. When exchanging an OTIO export made after moving a Blender project, rebind the media at the destination and verify their digests before treating it as portable. The code here qualifies that workflow as an isolated probe. Factory's standard editing export remains the existing picture-plus-program-mix mode. Fractional-frame sound endpoints and other desktop editors have separate qualification work.

## Reproduce

Use the Daily ZIP with original audio from the two-signal fixture described above. Run the existing locked editing extra and provide the local FFmpeg directory. Use a fresh run directory and Blender 5.3.0. Issue the Blender commands from a working directory outside the received project to cover relative-path resolution.

```text
uv run --locked --extra editing python tools/oss-probes/prepare_otio_audio_trial.py DAILY_AUDIO.zip RUN --ffmpeg-dir FFMPEG_BIN
blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python tools/oss-probes/blender_otio_audio_trial.py -- raw RUN/arrival/sources
blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python tools/oss-probes/blender_otio_audio_trial.py -- reference RUN/arrival/reference
blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python tools/oss-probes/blender_otio_audio_trial.py -- disabled-mix RUN/arrival/disabled-mix
blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python tools/oss-probes/blender_otio_audio_trial.py -- sources RUN/arrival/sources
```

Move the entire `RUN/arrival/sources` directory to `RUN/reopened/project`. This is a second move, after the preparer has moved the three OTIOZ archives. Then run the reopen, exchange and measurement probes.

```text
blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python tools/oss-probes/blender_otio_audio_trial.py -- reopen RUN/reopened/project
uv run --locked --extra editing python tools/oss-probes/repack_blender_otio_trial.py RUN
blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python tools/oss-probes/blender_otio_audio_trial.py -- roundtrip RUN/editor-arrival/project
python tools/oss-probes/measure_otio_audio_trial.py RUN --ffmpeg FFMPEG_BIN/ffmpeg.exe --archive-sha256 DAILY_AUDIO_SHA256
```
