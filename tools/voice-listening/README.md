# Local voice listening

Generate the five RU and five EN pairs on one Linux machine with the approved Denis and Joe ONNX files, their matching JSON configs, an isolated Piper 1.8.0 environment with ONNX Runtime 1.31.0, and a separate local eSpeak NG runtime. The generator verifies each weight and config against the pins before synthesis. Set `PYTHONPATH` or activate the local Piper environment. For an extracted distro eSpeak package, set `LD_LIBRARY_PATH` to its runtime library directory. The data parent contains `espeak-ng-data`.

```text
python tools/voice-listening/generate.py MODEL_DIRECTORY ESPEAK_EXECUTABLE ESPEAK_DATA_PARENT NEW_WAV_DIRECTORY
python tools/voice-listening/ballot.py build WAV_DIRECTORY NEW_LISTENING_DIRECTORY
python tools/voice-listening/ballot.py score LISTENING_DIRECTORY/scoring-key.json EXPORTED_BALLOT.json
```

Give the listener the self-contained `listening.html`. Keep the scoring key separately. The sheet balances the position of each engine across ten pairs, with two or three appearances on each side per language. The listener rates intelligibility and naturalness separately and may choose a tie or uncertainty. The export contains twenty choices bound to the packet's prompt, side mapping and WAV hashes. Score exports before combining observations across listeners.

On 3 December the regenerated Ubuntu clips ranged from 2.50 to 5.43 seconds in Edge. Offline decoding passed for 20 audible clips with zero outgoing HTTP requests. A synthetic set of choices exercised export and tally. Human preferences are pending. Packet ID `b83c6b16621bd88b4776dda3e42f64085968b995d968f0891e934f9f85afc485`. The HTML SHA-256 is `5b5e6dacd66b678a65e15f3b282a82e59363275b7057ed724db7bec1840e9eb2`. Earlier Windows recognition results refer to the earlier takes. [Model rights](../../docs/oss/OSS_LICENSE_AND_MODEL_RIGHTS.md#piper-voice-artifacts)
