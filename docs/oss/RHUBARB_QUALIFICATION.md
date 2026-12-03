# Rhubarb phonetic mouth-shape trial

The optional Beacon fixture renders seven authored mouth silhouettes from a supplied WAV on CPU. Windows and Ubuntu under WSL generated identical cue timing on all thirteen inputs. Recognition accuracy limits this configuration to experimentation. In a separate six-phone control, the expected shape occupied the majority of the central bins for **one of six** isolated English phones. The long /i/ matched. The remaining four vowels gave mainly shape B. The short isolated /m/ stayed closed in the idle position X. These controls use synthetic English speech. Natural RU and EN speech still needs independent reference timing.

## Reproduce the measured configuration

Use Rhubarb 1.14.0 for the target platform. Keep its executable, license, `res/sphinx/cmudict-en-us.dict` and `res/sphinx/en-us-phone.lm.bin`. For this trial populate `res/sphinx/acoustic-model` with the eight files from the pinned PocketSphinx v5.0.4 English acoustic model, including its README. This combination uses the English phone inventory in phonetic mode on both languages. The model totals 6,609,581 bytes. Each file matched its upstream Git blob. The release API supplied no digest for the enclosing ZIP. Each selected member was checked against the official ZIP directory CRC, and its observed SHA-256 is recorded. Keep the Rhubarb dependency notices and the model's BSD notice with redistributed components. The drawings are original Factory geometry. [Release](https://github.com/DanielSWolf/rhubarb-lip-sync/releases/tag/v1.14.0) · [Rhubarb terms](https://github.com/DanielSWolf/rhubarb-lip-sync/blob/9b9573cd21b253c9ba58739bbd1aa0b50b991bff/LICENSE.md) · [Model and notice](https://github.com/cmusphinx/pocketsphinx/tree/a9ec4b881de75771d8e6b8ded2823266589cbd5d/model/en-us/en-us) · [Checksums and receipts](RHUBARB_RESULTS.json)

The pinned phonetic recognizer uses the acoustic model and phone language model. Rhubarb's animation rules map its recognized phones to mouth shapes with contextual changes. The test selects A–F and idle shape X, then samples the half-open cue intervals at each output timestamp. Frames past the end of the WAV use X. [Recognizer](https://github.com/DanielSWolf/rhubarb-lip-sync/blob/9b9573cd21b253c9ba58739bbd1aa0b50b991bff/rhubarb/src/recognition/PhoneticRecognizer.cpp) · [Animation rules](https://github.com/DanielSWolf/rhubarb-lip-sync/blob/9b9573cd21b253c9ba58739bbd1aa0b50b991bff/rhubarb/src/animation/animationRules.cpp)

Generate the Beacon landmarks with the [existing gesture command](../../tools/pose-motion/fixtures/README.md#render-a-speaking-gesture). Use a fresh output name and the trial WAV. The renderer copies the supplied WAV once for recognition, hashing and encoding.

```text
python tools/pose-motion/fixtures/render_beacon.py motion-depth-15/motion/landmarks.json phonetic.mp4 --ffmpeg PATH_TO_FFMPEG --audio narration.wav --rhubarb PATH_TO_RHUBARB
python tools/oss-probes/rhubarb_phone_controls.py --espeak PATH_TO_ESPEAK_NG --rhubarb PATH_TO_RHUBARB
```

The phone control synthesizes the six fixed English phones with eSpeak NG 1.52.0, measures their active signal and scores the central half of each at 10 ms resolution. Rhubarb's pinned rules supply the expected shape. The measured /m/ had only one eligible bin. The test exercises recognition and shape selection together. A pronunciation score or listener rating would require separate evidence.

## Recorded output

| Clip | Cues | Windows, total s | Ubuntu, total s | Decoded frames |
|---|---:|---:|---:|---:|
| Russian, 15 s | 73 | 4.04 | 6.44 | 360 |
| English, 5 s | 29 | 2.12 | 2.55 | 120 |

Both platforms matched the authored silhouette width and height in every decoded source frame. The Russian Creative Library export preserved those dimensions within one pixel over 360 frames and passed restart, account isolation and withdrawal. The listening corpus supplied ten Piper recordings. Three further inputs covered the longer Russian take, three seconds of silence, and two copies of an English utterance separated and surrounded by one-second pauses. All 300 inserted silent centisecond bins gave X. The receipt includes input digests, reference counts and exact cue-track hashes. [Measurements](RHUBARB_RESULTS.json)

## Comparison with native Piper timing

On each system Piper produced 664 token spans on the ten scripts, covering every PCM sample. The Ubuntu set contained 845,568 samples and the Windows set 848,128. Enabling timing reproduced each platform's ten ordinary Piper WAVs byte for byte. The ten separate eSpeak controls also reproduced. The two environments used different ONNX Runtime builds. A timing file from the other recording was rejected before rendering.

The Windows Rhubarb recognizer was compared with Piper's synthesis spans separately for each set of recordings. The comparison selected nine IPA tokens with single-shape reference rules and scored 10 ms bins in the central half of each token. On the Ubuntu-origin speech an exact majority matched for 13 of 42 Russian spans and 18 of 38 English spans. On Windows-origin speech the counts were 17 of 42 and 18 of 38. This measures agreement with the synthesizer's token clock. Independent perceptual assessment remains open. [Results and per-shape counts](PIPER_ALIGNMENT_RESULTS.json)

```text
python tools/oss-probes/rhubarb_piper_reference.py NEW_WAV_DIRECTORY --rhubarb PATH_TO_RHUBARB
```

The native-timing fixture also passed the real Russian Factory cut with locally synthesized speech on each OS. The acceptance compares the two authored chin colors to classify anti-aliased boundary pixels before measuring the mouth at each frame. A fixed dark-pixel threshold had excluded both tips of the idle stroke in one Windows frame. The nearest-color check retains the one-pixel tolerance and measured zero dimension change for the Windows-origin cut. [Renderer and reproduction](../../tools/voice-listening/README.md#export-phoneme-timing-with-the-audio)
