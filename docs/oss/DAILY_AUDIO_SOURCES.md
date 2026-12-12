# Original audio tracks for a saved Daily assembly

The existing Daily editing ZIP contains the finished picture and mix in the exact MP4, plus its assembly receipt. For an assembly with recorded audio, **Download bundle with original WAVs** also includes the original authorized narration and selected dialogue recordings, a JSON source manifest, and an Audacity file list. Extract the ZIP and open `audio-sources.lof` in Audacity. The WAVs and manifest can also be used manually in other editors. The MP4 contains baked picture layers and the finished mix. The independent WAV tracks represent the inputs before the Factory mix, so their gains and combination can differ from its finished audio.

The download uses the selected completed job, its frozen shot IDs and the saved grant for each recording. The server verifies the master digest, scopes the original files to the account, rechecks their current permissions and checks the WAV bytes and sample facts against the receipt. Scene starts are integer microseconds in the final assembly clock. Source sample count and rate describe each recording's actual duration. Shared narration starts at zero. Dialogue starts at its bound scene, independent of order in API input. The original bundle is still available for all assemblies.

## SOURCE_REVIEWED

The [Audacity LOF importer](https://github.com/audacity/audacity/blob/86d74c770974b25188ca2f23bcce47c1181bd08a/modules/import-export/mod-lof/ImportLOF.cpp) at `86d74c770974b25188ca2f23bcce47c1181bd08a` (`Audacity-3.7.9`) resolves relative file names next to the file list and moves each imported track to its stated offset. Factory uses that public file format to reuse Audacity's importer. The archive uses fixed ASCII base names and numeric offsets. Audacity is a stand-alone GPLv3 application with individual source terms in its [license](https://github.com/audacity/audacity/blob/86d74c770974b25188ca2f23bcce47c1181bd08a/LICENSE.txt). No upstream code, binaries, assets or models are distributed with Factory. The Windows test used the official [portable x64 release](https://github.com/audacity/audacity/releases/tag/Audacity-3.7.9), archive SHA-256 `6ace99628c02ae345690183950bf76ee7aeacdaa1a3693e98a6f971642cd2da7`. Import requires an ordinary CPU and PCM-capable editor, plus the storage needed to unpack the ZIP.

Audacity is the direct audio handoff. The tagged [OpenTimelineIO project export](EDITABLE_TIMELINE.md) remains the picture-edit interchange with one finished audio mix. Its current bundle and Blender import cover picture ranges from the rendered master. Separate editable picture and graphics layers still require authorized source assets and independent timeline qualification.

## RUNTIME_TESTED and Factory integration

The Factory CPU worker produced a 15-second edition from three picture takes with bundled stereo narration and a mono dialogue signal. The optional ZIP exported both WAVs byte-for-byte, verified the existing MP4 and receipt, and reproduced the same zip bytes on re-download. Test requests for corrupt audio, a newly restricted planning voice, and a different account were denied. The standard ZIP path retained its two files.

On Windows, Audacity opened the exported file list from outside its directory. The native editor reported separate clips at 0–3 s and 5–7 s. It moved the dialogue to 6–8 s while leaving narration at 0–3 s, then exported 8 seconds of stereo WAV at 44.1 kHz. FFmpeg detected the gap from 3.0000 s to 5.999977 s. The audio example uses locally generated PCM, with no external media or voice material. No editor automation is required to use the Factory download.

On the running Factory app, Edge downloaded the exact saved edition's package. Its master SHA-256 was `979ffe849520e5e1efe1c0defe0f3d4581f03e00973567e5066906a33952f43c`. Both source WAVs and the LOF matched the files imported by Audacity.

| Downloaded entry | SHA-256 |
|---|---|
| `audio-sources.lof` | `5b6f0a6e58bbea0dfb8b97f88de80de2158b314a502f2709f08815fa12b6b717` |
| `narration.wav` | `410a303b0f725ac404e799431f177d87a6efd46d36ec96c6da60745d92c81229` |
| `dialogue-02.wav` | `e280b8c6afe9e8a1bf23fa8101fe57517e8015fb054db61f46f5076884a4052e` |

* **ADOPT** Audacity's LOF interchange for original Daily audio.
* **DEFER** applying clip movements back into a Factory edition. Review still addresses the assembly produced by Factory.
* **TEST_FIRST** optional separate OTIO audio tracks for a desktop video editor using the same input lineage. Test track offsets, mix muting, media resolution and round-trip behavior on the current two-track fixture.
