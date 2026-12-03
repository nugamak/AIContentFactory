# Loudness of the voice pairs and finished masters

The five Russian Piper takes were 4.0 to 6.0 LU louder than their eSpeak counterparts. Across the English pairs the absolute difference was 0.3 to 2.3 LU, with each engine louder on at least one pair. This affects the listening comparison. The new offline sheet plays copies matched within each pair. The original masters, audition recordings and timing files retain their own hashes. [Per-pair gains and measurement receipts](LOUDNESS_RESULTS.json)

## Meters and inputs

Windows and Ubuntu each measured the same 25 files. These comprised the twenty original listening WAVs, the concatenated Russian voice and four AAC video masters. FFmpeg decoded the first audio stream to 48 kHz float PCM with its original channel count. Three measurements consumed that buffer: FFmpeg's `ebur128` integrated summary, the input fields of `loudnorm`, and pyloudnorm 0.2.0 with its default and DeMan filters. The five controls covered silence, mono tone, half amplitude, dual mono and a quiet intro before the tone. Halving amplitude decreased the reading by about 6.02 LU and adding an identical second channel increased it by about 3.01 LU. The `ebur128` silence summary displays the -70 LUFS floor. The other two meters returned a nonfinite integrated reading. [FFmpeg ebur128](https://ffmpeg.org/ffmpeg-filters.html#ebur128-1) · [FFmpeg loudnorm](https://ffmpeg.org/ffmpeg-filters.html#loudnorm) · [Source and filter definitions](https://github.com/csteinmetz1/pyloudnorm/tree/b8d67bfd3ce5deef872f688fcfa491a0ca69fddd/pyloudnorm)

| Master | ebur128 integrated, LUFS | loudnorm input, LUFS | pyloudnorm DeMan, LUFS | loudnorm input true peak, dBTP |
|---|---:|---:|---:|---:|
| Russian, 15 s, Mark / Rhubarb / Piper timing | -16.8 | -16.80 | -16.765 | -0.41 |
| English, 5 s, Piper timing | -20.3 | -21.47 | -20.252 | -0.16 |

Within each OS all three Russian masters had the same decoded PCM hash. Across systems all 21 source WAVs decoded to identical PCM. The four MP4 decodes retained a different number of trailing samples on FFmpeg 8 and 9. All four meter readings and the reported true peaks nevertheless agreed across systems to the precision recorded in the results. The English master illustrates why reports for short clips need to name the meter. Use the existing FFmpeg for the listening preparation and pyloudnorm for independent diagnostics. Factory's existing silence check and publishing policy keep their current thresholds.

## Reproduce the measurements

Use Python 3.11 or later with NumPy, SciPy and pyloudnorm 0.2.0 in a separate environment. The five imported pyloudnorm Python modules matched the pinned upstream blobs after newline normalization. The 10,879-byte wheel contains ten members and its declared license is MIT. REA inspected the wheel structure. The receipt contains its digest, resource evidence and both FFmpeg versions. [Upstream notice](https://github.com/csteinmetz1/pyloudnorm/blob/b8d67bfd3ce5deef872f688fcfa491a0ca69fddd/LICENSE) · [Release files](https://pypi.org/project/pyloudnorm/0.2.0/#files)

```text
python tools/oss-probes/loudness_compare.py --ffmpeg PATH_TO_FFMPEG --ffprobe PATH_TO_FFPROBE master.mp4 source.wav
```

The [listening guide](../../tools/voice-listening/README.md#match-levels-for-a-blind-comparison) reproduces the matched packet using FFmpeg alone for audio processing. Each matched pair had a measured residual of 0.0 LU at the meter's 0.1 LU display precision. The packet and all twenty WAV digests reproduced on Windows and Ubuntu. Edge decoded every clip offline and exported a synthetic ballot. Naturalness and intelligibility still need human ratings.
