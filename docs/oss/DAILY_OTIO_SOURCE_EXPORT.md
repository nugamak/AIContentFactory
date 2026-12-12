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
