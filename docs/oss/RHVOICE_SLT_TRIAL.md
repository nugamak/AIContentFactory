# RHVoice SLT speech, captions and a timed Tavi action

The local trial produced matching English PCM, word callbacks and WebVTT cues on Windows and Ubuntu WSL. The optional command accepts an operator's plain English line with ASCII punctuation. The standalone Tavi renderer uses a selected word to cue either eye while NVIDIA Mark continues driving the face on CPU. Existing Avatar Studio voice menus use their existing profiles. [Checksums, timing and controls](RHVOICE_SLT_RESULTS.json)

## What ran

The upstream SLT directory attributes the voice training and speaker, and assigns the CMU license to the voice and recordings. The CMU Arctic authors describe their speech synthesis corpus and commercial-use terms. Debian's component-specific copyright record also identifies SLT under CMU terms. The upstream engine documentation describes its LGPL/GPL build options and separate notices for voices. These are separate provenance records for this local evaluation. Product distribution of the engine, language data and voice requires a packaging and notices decision. The trial uses an operator-provisioned copy. [SLT voice notice](https://github.com/RHVoice/slt-eng/blob/c17dded68322016aba2868d9c29f11bba14d275f/Readme-en.txt) · [CMU Arctic authors](https://www.cs.cmu.edu/~awb/papers/ssw5/arctic.pdf) · [Debian component notices](https://sources.debian.org/src/rhvoice/1.14.0-2/debian/copyright) · [Engine and voice notices](https://github.com/RHVoice/RHVoice/blob/8a819d0b481bb40c4c62f5293d1997e5918625c9/doc/en/License.md)

The Windows trial extracted the official 1.18.201 NVDA add-on and used its 64-bit DLL and Python C-ABI declarations. Ubuntu used the separately extracted 1.14.0-3 shared library with those same declarations. Ubuntu's standalone `RHVoice-test -p Slt` reproduced all five WAV digests independently. The 43 voice files and 19 language files matched their Git blob IDs. The two compressed source archives totaled 5,859,045 bytes. [Release 1.18.2](https://github.com/RHVoice/RHVoice/releases/tag/1.18.2) · [Pinned voice](https://github.com/RHVoice/slt-eng/tree/c17dded68322016aba2868d9c29f11bba14d275f) · [English data](https://github.com/RHVoice/English/tree/8a2ea34df72a190dae245460aeb20a867d64775c) · [Native callbacks](https://github.com/RHVoice/RHVoice/blob/8a819d0b481bb40c4c62f5293d1997e5918625c9/src/include/RHVoice.h)

The five reference recordings totaled 18.465 seconds. The same pinned CPU recognizer as the Piper comparison made one edit in 56 reference words, substituting “editor” for “avatar.” Earlier results on the same text were six edits for Joe and zero for eSpeak. The test measures agreement with this recognizer. Listener judgments of naturalness and intelligibility are open. [Earlier protocol](PIPER_ESPEAK_ASR_RESULTS.json) · [SLT transcripts](RHVOICE_SLT_RESULTS.json)

## Reproduce the local trial

Extract the original add-on to a private dependency folder, preserving its notice. Use its `synthDrivers/RHVoice` directory as `BINDING`. Place the complete pinned data trees under `DATA/languages/English` and `DATA/voices/slt`. On Ubuntu supply the extracted `libRHVoice.so.5` from `librhvoice5_1.14.0-3_amd64.deb` with `--linux-library` and put its locally provisioned library directory on `LD_LIBRARY_PATH`. Each command writes to a new directory. Omitting `--text` runs the five fixed English prompts.

```text
python tools/oss-probes/rhvoice_slt.py BINDING DATA take --text "Watch closely. I can wink and keep talking."
python tools/oss-probes/tavi_spoken_cue.py take line movie --word 5 --side right --seconds 5 --model MARK_MODEL_DIRECTORY --ffmpeg PATH_TO_FFMPEG
```

The first tool exports a 24 kHz mono WAV, WebVTT and the native word-start and word-end callbacks on the PCM delivery clock. The second runs in the separate Mark environment with the existing verified skin model. It renders a 540×960 H.264 MP4 with AAC audio and a selectable English subtitle track. Enable captions in the player for on-screen text. The starting frame is the closest 30 fps frame to the selected word's callback. Screen-left and screen-right use the viewer's perspective.

The subsequent [OpenScene adaptation](EDIT_COMPONENT_REFRESH.md) also writes a matching numbered SubRip file and its SHA-256. Use `line.srt` when importing the spoken take into an editor that accepts external subtitles.

The short line cued “wink” at 1.440 seconds. On the right-eye take the decoded amber area fell from 187 pixels to one, remained there for four frames and returned to 187. The opposite eye measured 192 throughout the hold. A separate left-eye take and a new 15-second right-eye line also passed on both systems. Every file preserved the caption cue texts and timestamps, had visible mouth-region change and aligned with its source WAV at zero measured sample lag. The comparison decoded all six masters on Windows. The earlier Wan first-frame trial on this identity missed the directed wink. This result qualifies the authored control on the Tavi rig. [Earlier neural comparison](VACE_MOTION_RESULTS.json)
