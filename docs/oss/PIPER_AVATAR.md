# Local Piper voices in Avatar Studio

Save a fictional character version with **Piper · Denis** (Russian) or **Piper · Joe** (US English) in Creative Library. In Avatar Studio select that version, choose text, generate and listen to the WAV, record the basis for using the audio and generate the video. A completed 15-second source can be sent to OpenEdit and Review. Selecting an older character version selects its saved voice.

## What Factory uses

The adapter invokes the unmodified CPU CLI from `piper-tts==1.8.0` with a UTF-8 input file. It passes the resulting PCM through the existing recording validation, rights confirmation and Avatar queue. Factory uses its existing fictional Mira rig. The wheel, native libraries and voices are operator-provisioned separately. [CLI and model loader at 639388b](https://github.com/OHF-Voice/piper1-gpl/tree/639388b6317fc4731e91d53da42aea68fd4166ff/src/piper) · [GPL engine license](https://github.com/OHF-Voice/piper1-gpl/blob/639388b6317fc4731e91d53da42aea68fd4166ff/COPYING)

The two named ONNX files come from `rhasspy/piper-voices@670c4b326e8dfbdbbe6c14a9c5f56d4bb93dcd05`. The cards identify CC0 recording sets and the Flemish rdh base. Keep the model cards and trainer permissions with the locally selected voices. The dataset grant alone does not establish a general right to redistribute trained weights or present a named speaker as endorsing a product. [Denis card](https://huggingface.co/rhasspy/piper-voices/blob/670c4b326e8dfbdbbe6c14a9c5f56d4bb93dcd05/ru/ru_RU/denis/medium/MODEL_CARD) · [Joe card](https://huggingface.co/rhasspy/piper-voices/blob/670c4b326e8dfbdbbe6c14a9c5f56d4bb93dcd05/en/en_US/joe/medium/MODEL_CARD) · [Rights and file identities](OSS_LICENSE_AND_MODEL_RIGHTS.md)

Factory already offered eSpeak NG for both languages. RHVoice SLT produced English speech in a separate trial. The named Evgeniy models have NC-ND restrictions. Chatterbox adds larger weights and conditioning-audio provenance. Piper ran both selected voices on CPU with 126,443,968 bytes of weights and reuses the same recording-to-Review path. Human listening preference remains unmeasured. [RHVoice SLT trial](RHVOICE_SLT_TRIAL.md) · [Other candidates and exact upstream sources](VOICE_ALTERNATIVES.md)

## Operator configuration

On Windows, put the executable and voice files on a local drive without junctions or other reparse points along their paths. Avatar Studio checks this before inspecting files so that opening the voice selector cannot access an SMB share. Linux operators should provision the local directories themselves.

1. Provision the trusted Piper CLI and its dependencies in a dedicated environment. The tested environment used `piper-tts==1.8.0` and `pathvalidate==3.3.1`. Retain the applicable notices.
2. Set `FACTORY_AVATAR_PIPER_BIN` to the absolute launcher path and `FACTORY_AVATAR_PIPER_SHA256` to its lowercase SHA-256. The launcher hash covers that file. Keep its interpreter and installed dependencies under operator control.
3. Set `FACTORY_AVATAR_PIPER_MODELS` to an absolute directory. Place each approved `ru_RU-denis-medium.onnx` or `en_US-joe-medium.onnx` and its matching `.onnx.json` there. Each installed pair is advertised independently. The engine and both files for the selected voice are hash-checked before synthesis. Restart the API with these settings.

## Measured user scenario

In Edge, two new character versions were saved, reopened in Avatar Studio, given new text and sent to the real GPU queue. The CPU Review worker rendered an exact OpenEdit 0.11.2 master from each take. Both masters played to the end. Correlation compares the generated WAV with the same-start speech region decoded from the master, each downmixed to mono at 16 kHz. [Job IDs, digests, streams and measurements](PIPER_AVATAR_RESULTS.json)

| Voice | Line entered | WAV duration | Master | Audio correlation |
|---|---|---:|---|---:|
| Denis | Привет! Сегодня мы записываем новую реплику. | 3.762 s | 450 frames, 15 s | 0.99860 |
| Joe | Welcome back. Today we are recording a new line. | 3.437 s | 450 frames, 15 s | 0.99770 |

Both masters contain H.264 at 1080×1920, 30 fps and AAC at 48 kHz. Approval and publication remain separate operator actions. This run used Windows for actual Piper, MARK, OpenEdit and browser playback. Hosted tests cover the adapter contract without those optional weights or GPU.
