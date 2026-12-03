# LiveTalking audio and avatar qualification

Review date 2026-12-03. Factory benchmark base `4fe8a1c9d63d3f1125ef69b96db1b60160e69a89`. The current inventory classification is SOURCE_REVIEWED. The executable evidence covers four audio methods on the pinned source. Full avatar inference and a finite MP4 remain open.

## Provider paths

The default configuration selects Wav2Lip. The startup code also registers MuseTalk and Ultralight. The audio upload handler dispatches the supplied bytes to the session. A Factory WAV can enter here without invoking an upstream TTS service. [Configuration](https://github.com/lipku/LiveTalking/blob/586955062a6bc7c2068c482f919aab9fb9a8f603/config.yaml) · [Startup](https://github.com/lipku/LiveTalking/blob/586955062a6bc7c2068c482f919aab9fb9a8f603/app.py#L135-L158) · [Audio route](https://github.com/lipku/LiveTalking/blob/586955062a6bc7c2068c482f919aab9fb9a8f603/server/routes.py#L96-L132)

| Path | Runtime and preprocessing | Commercial pilot decision |
|---|---|---|
| Wav2Lip | Quick start renames `wav2lip256.pth` and supplies a demo identity archive. Preparing another identity needs face crops and landmarks. The SFD loader retrieves a detector if local `s3fd.pth` is missing. | The examined download instructions supply neither a rights chain for the 256 checkpoint nor a likeness grant for the demo. The original Wav2Lip authors restrict the public LRS2 models to noncommercial use. The ancestry of the 256 checkpoint remains unverified. [Setup](https://github.com/lipku/LiveTalking/blob/586955062a6bc7c2068c482f919aab9fb9a8f603/README-EN.md#L97-L111) · [Detector](https://github.com/lipku/LiveTalking/blob/586955062a6bc7c2068c482f919aab9fb9a8f603/avatars/wav2lip/face_detection/detection/sfd/sfd_detector.py#L11-L26) · [Original Wav2Lip terms](https://github.com/Rudrabha/Wav2Lip#disclaimer) |
| MuseTalk | The loader consumes a v1.5 UNet and local VAE. Preparing a character calls face detection and face-recognition landmarks, writes crops and masks, and projects the frames into latents. Audio uses Whisper features. | The v1.5 notice gives MIT model terms and directs commercial users to the HDTF owner about its training data. That outstanding permission also applies when supplying original portraits. [Loader](https://github.com/lipku/LiveTalking/blob/586955062a6bc7c2068c482f919aab9fb9a8f603/avatars/musetalk/utils/utils.py#L14-L31) · [Preparation](https://github.com/lipku/LiveTalking/blob/586955062a6bc7c2068c482f919aab9fb9a8f603/avatars/musetalk/utils/preprocessing.py) · [Avatar creation](https://github.com/lipku/LiveTalking/blob/586955062a6bc7c2068c482f919aab9fb9a8f603/avatars/musetalk/genavatar.py) · [MuseTalk notice](https://github.com/TMElyralab/MuseTalk/blob/c7513c27150a86d8c11222a5058940269fd06196/NOTICE) |
| Ultralight | Local HuBERT generates features. The identity directory supplies its own `ultralight.pth`, frame images and coordinates. | Qualify the exact HuBERT checkpoint, identity-specific training weights, source footage and performer permission together. No such matched package has been established for the pilot. [Audio loader](https://github.com/lipku/LiveTalking/blob/586955062a6bc7c2068c482f919aab9fb9a8f603/avatars/ultralight/audio2feature.py#L5-L13) · [Identity loader](https://github.com/lipku/LiveTalking/blob/586955062a6bc7c2068c482f919aab9fb9a8f603/avatars/ultralight_avatar.py#L63-L84) |

The upstream code license is Apache-2.0. No upstream code or weights are bundled with Factory by this change. The probe reads an independently obtained Git blob, verifies its object ID and loads only the four methods under test. [License](https://github.com/lipku/LiveTalking/blob/586955062a6bc7c2068c482f919aab9fb9a8f603/LICENSE) · [Pinned audio methods](https://github.com/lipku/LiveTalking/blob/586955062a6bc7c2068c482f919aab9fb9a8f603/avatars/base_avatar.py)

## Measured WAV behavior

At 25 video fps, both byte and path entry points emitted the same frames, event sequence and PCM digest. Their audio clock uses 320 samples at 16 kHz. A 319-sample WAV produced zero frames. Inputs of 320 through 639 samples produced one frame with only an end event. A signal confined to the right channel produced 640 samples of silence. Two 22.05 kHz utterances lost 21 and 290 resampled tail samples respectively (1.31 and 18.13 ms).

The tested offline preparation uses FFmpeg to downmix and resample, pad short clips to two blocks, and complete the last block with zeros. All six mono fixtures retained their exact nonzero samples in order. All 640 right-channel-only fixture samples remained audible after downmix. Both upload entry points emitted start and end on every prepared fixture. Apply this conditioning to a future avatar input copy. Keep the approved source audio and timeline for mastering.

```text
ffmpeg -i input.wav -af aformat=sample_rates=16000:channel_layouts=mono,apad=whole_len=640,asetnsamples=n=320:p=1 -c:a pcm_s16le prepared.wav
python tools/oss-probes/livetalking_audio.py base_avatar.py ru-1-espeak.wav en-1-piper.wav --ffmpeg PATH_TO_FFMPEG
```

The Python probe requires NumPy, SoundFile and resampy. Download `avatars/base_avatar.py` from the revision above. The expected Git blob is `28c826ad92ad74f0b9eae3c4aade217f07b884a9`. The result validates audio delivery up to the feature queue. The next visual acceptance requires a commercially qualified model, offline preprocessor, owned or consented identity, and real five- and fifteen-second renders. [Probe](../../tools/oss-probes/livetalking_audio.py)
