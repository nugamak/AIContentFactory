# Local voice listening

Generate the five RU and five EN pairs on one Linux machine with the approved Denis and Joe ONNX files, their matching JSON configs, an isolated Piper 1.8.0 environment with ONNX Runtime 1.31.0, and a separate local eSpeak NG runtime. The generator verifies each weight and config against the pins before synthesis. Set `PYTHONPATH` or activate the local Piper environment. For an extracted distro eSpeak package, set `LD_LIBRARY_PATH` to its runtime library directory. The data parent contains `espeak-ng-data`.

```text
python tools/voice-listening/generate.py MODEL_DIRECTORY ESPEAK_EXECUTABLE ESPEAK_DATA_PARENT NEW_WAV_DIRECTORY
python tools/voice-listening/ballot.py build WAV_DIRECTORY NEW_LISTENING_DIRECTORY
python tools/voice-listening/ballot.py score LISTENING_DIRECTORY/scoring-key.json EXPORTED_BALLOT.json
```

Give the listener the self-contained `listening.html`. Keep the scoring key separately. The sheet balances the position of each engine across ten pairs, with two or three appearances on each side per language. The listener rates intelligibility and naturalness separately and may choose a tie or uncertainty. The export contains twenty choices bound to the packet's prompt, side mapping and WAV hashes. Score exports before combining observations across listeners.

On 3 December the regenerated Ubuntu clips ranged from 2.50 to 5.43 seconds in Edge. Offline decoding passed for 20 audible clips with zero outgoing HTTP requests. A synthetic set of choices exercised export and tally. Human preferences are pending. Packet ID `b83c6b16621bd88b4776dda3e42f64085968b995d968f0891e934f9f85afc485`. The HTML SHA-256 is `5b5e6dacd66b678a65e15f3b282a82e59363275b7057ed724db7bec1840e9eb2`. Earlier Windows recognition results refer to the earlier takes. [Model rights](../../docs/oss/OSS_LICENSE_AND_MODEL_RIGHTS.md#piper-voice-artifacts)

## Match levels for a blind comparison

Use the same twenty approved recordings. The preparer measures integrated loudness with FFmpeg's `ebur128` at 48 kHz. Within each pair it copies the quieter recording and applies a single attenuation to the louder one. It verifies the output's sample count, mono PCM16 format at 22,050 Hz and integrated loudness, then writes the input and output hashes and gain to `levels.json`. Both output directories must be new.

```text
python tools/voice-listening/match_levels.py WAV_DIRECTORY NEW_MATCHED_WAV_DIRECTORY --ffmpeg PATH_TO_FFMPEG
python tools/voice-listening/ballot.py build NEW_MATCHED_WAV_DIRECTORY NEW_LISTENING_DIRECTORY --seed 3726
```

The recorded packet ID is `baf9b5fa2bb5774c4732abfe43a3bf0cdf5d9495c96af665ceff2226553d4cb1` for the December Ubuntu voices prepared on either tested OS with that seed. Use its scoring key only for ballots from the matched sheet. [Platform measurements](../../docs/oss/LOUDNESS_RESULTS.json)

## Compare English SLT and Joe

Supply a five-prompt [SLT recording directory](../../docs/oss/RHVOICE_SLT_TRIAL.md) whose receipt includes the prompt texts, and the ten-prompt Piper directory generated with `--alignments`. Each source WAV must match its synthesis receipt. The preparer converts all ten English recordings to 22,050 Hz mono PCM16, removes source metadata and matches integrated loudness within each pair. The listener receives only `listening.html`. Keep `levels.json` and `scoring-key.json` with the operator.

```text
python tools/voice-listening/compare_slt_joe.py SLT_DIRECTORY PIPER_DIRECTORY NEW_PACKET --ffmpeg PATH_TO_FFMPEG
python tools/voice-listening/ballot.py score NEW_PACKET/scoring-key.json EXPORTED_BALLOT.json
```

Windows and Ubuntu produced packet `f94c75b9c8dc0478b7f78ca0f4b62a801a937812f0714c63e99ddaf715eedf8f` with the same input recordings and side order (reproduction seed 51891). Within-pair loudness differences were 0.0 LU at FFmpeg's 0.1 LU precision. Offline Edge decoded all ten tracks (3.00–4.82 seconds) with no HTTP requests. An automated ballot exercised download and tally. Human preference for the two voices is pending.

## Export phoneme timing with the audio

Append `--alignments` to the generator command in an isolated Piper 1.8.0 environment with the optional ONNX alignment dependency. Piper exposes an additional output in memory and reports the number of samples assigned to each token during the same synthesis pass. Each native timing file carries the voice, WAV SHA-256, sample rate, sample count and ordered token durations. Use the timing file only with its matching WAV. Both reference models reproduced their ordinary audio within each tested environment. Waveforms and durations differed between the Windows and Ubuntu runtimes. [Upstream loader](https://github.com/OHF-Voice/piper1-gpl/blob/639388b6317fc4731e91d53da42aea68fd4166ff/src/piper/voice.py) · [In-memory alignment output](https://github.com/OHF-Voice/piper1-gpl/blob/639388b6317fc4731e91d53da42aea68fd4166ff/src/piper/patch_voice_with_alignment.py) · [Checksums by platform](../../docs/oss/PIPER_ALIGNMENT_RESULTS.json)

To reproduce the Russian 15-second gesture, concatenate the PCM of takes 1, 2 and 4 in that order. Append 4,410 zero samples after each take, including the last. Store the resulting 22,050 Hz mono 16-bit signal in `joined.wav`. The following command verifies the existing PCM and the input files against their individual timing records, then writes a matching timing file. The English example uses `en-1-piper.wav` and its own timing file directly.

```text
python tools/voice-listening/join_alignments.py joined.wav ru-1-piper.wav ru-2-piper.wav ru-4-piper.wav --pause-ms 200 --output joined.alignment.json
python tools/pose-motion/fixtures/render_beacon.py motion-depth-15/motion/landmarks.json beacon-aligned.mp4 --ffmpeg PATH_TO_FFMPEG --audio joined.wav --piper-alignment joined.alignment.json
```

## Assemble several lines for a Daily video

From the repository root, pass the takes in speaking order. Each WAV needs its matching `.alignment.json` beside it. The tool checks the original PCM, voice and sample clocks. It writes the narration and its verified timing to a new directory. Pauses include a final pause and count toward the 15-second maximum. The operation uses the Python standard library.

```text
python tools/voice-listening/join_alignments.py english en-1-piper.wav en-2-piper.wav en-4-piper.wav --pause-ms 200 --create
python tools/pose-motion/fixtures/render_beacon_tilt.py PORTRAIT_DIRECTORY english-take --audio english/narration.wav --piper-alignment english/narration.alignment.json --ffmpeg PATH_TO_FFMPEG
```

Bind `english-take/scene.mp4` as the character's Action for a 15-second square 480p shot. In Daily production choose that shot, upload `english/narration.wav`, record the permission for local editing, and render. For the Russian take, use RU files 1, 2 and 4 with the same pause. In the separate media environment with SciPy, NumPy, OpenCV and Pillow, check the downloaded MP4 against its source.

```text
python tools/pose-motion/fixtures/verify_spoken_cut.py daily.mp4 english english-take/receipt.json PORTRAIT_DIRECTORY/receipt.json --ffmpeg PATH_TO_FFMPEG --ffprobe PATH_TO_FFPROBE
```

The checker verifies both presentation timelines, classifies every mouth and compares each utterance between authored pauses with the decoded soundtrack. [Results for both languages](../../docs/oss/DAILY_SPOKEN_RESULTS.json)

## Compare portrait motion

Build a self-contained offline sheet from four Daily masters of the fitted MakeHuman portrait. For each recording, the two takes must use the same speech, alignment, original poses, output dimensions, frame rate, duration and video quality. Each `RENDER` directory contains the renderer receipt. Each `DAILY` directory contains the matching final MP4 and Daily receipt.

```text
python tools/voice-listening/portrait_ballot.py build PACKET --ru-held RU_HELD_RENDER RU_HELD_DAILY --ru-blended RU_BLEND_RENDER RU_BLEND_DAILY --en-held EN_HELD_RENDER EN_HELD_DAILY --en-blended EN_BLEND_RENDER EN_BLEND_DAILY
python tools/voice-listening/portrait_ballot.py score PACKET/operator/scoring-key.json RETURNED_BALLOT.json
```

Give reviewers `PACKET/review.html`. Keep the scoring key with the operator. Each reviewer watches both sides in each language, rates lip sync and naturalness independently, then downloads the completed ballot. A tie and an uncertain answer are both available. The sheet balances the two sides across languages. [Master qualification](../../docs/oss/MAKEHUMAN_SPEECH_TRIAL.md#teeth-and-tongue)
