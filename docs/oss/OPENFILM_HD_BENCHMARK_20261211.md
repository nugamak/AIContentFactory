# OpenFilm NVENC and Factory x264 at Full HD — 11 December 2026

## What ran

The [earlier 480-square test](OPENFILM_ENCODER_RESULTS.json) compared different output bitrates. This follow-up holds the decoded input frames constant and calibrates OpenFilm's bitrate mode against the actual Factory video payload. It measures the video-encoding part of Review delivery. Composition, subtitles, audio, queue handoff and approval rendering are outside this comparison.

The isolated Windows probe reuses the Factory Review H.264 configuration from the measured base `e3f9f4c1f45c4a93df01f96f15e673061a6a5b4e` with x264 medium, CRF 20, High profile, GOP 60 and eight encoder threads. The source files used for the Review encoder, GPU admission and comparison timestamps match the updated branch base `7d1d647`. The probe uses Factory's existing source colour conversion and output tags, normalizes each source to the first eight seconds at 30 fps, and stores the normalized frames losslessly as FFV1. The input retains its original width and height in all three cases. Each measured command includes software decoding of the same FFV1 file and writing the complete MP4. [Factory Review profile](../../factory/backend/review/master.py)

The pinned OpenFilm MIT module at `a097e440f3c1b34f89f63887a2bdb095526eca80` discovers and tests the device encoder, then supplies P5 VBR options through `chipDelivery`. Use the Factory GPU mutex for detection and each NVENC batch. Compare the measured bitstream payload with the CPU control, calibrating target VBR to within 5% when the encoder permits. Score the actual output separately from the short upstream device check. The CQ18 variant uses the original OpenFilm high-quality options at the CPU's measured nominal bitrate. Report its actual payload separately. [OpenFilm source](https://github.com/openfilm/openfilm/blob/a097e440f3c1b34f89f63887a2bdb095526eca80/packages/openfilm/src/encoders.mjs) · [MIT terms](https://github.com/openfilm/openfilm/blob/a097e440f3c1b34f89f63887a2bdb095526eca80/packages/openfilm/LICENSE)

| Source | Native frame | Content and rights |
|---|---:|---|
| Video Codec Test blue sky | 1920 × 1080 | Detailed trees, sky gradients and camera rotation. Taurus Media Technik, CC0. [Source record](https://commons.wikimedia.org/wiki/File:Video_Codec_Test_blue_sky_1080p25.y4m.webm) |
| Video Codec Test tractor | 1920 × 1080 | Camera following a tractor across textured fields. Taurus Media Technik, CC0. [Source record](https://commons.wikimedia.org/wiki/File:Video_Codec_Test_tractor_1080p25.y4m.webm) |
| Factory Denis reference master | 1080 × 1920 | Existing authored Factory character, local Piper speech and approval-ready video from the voice pilot. The probe reads the video stream only. [Factory pilot and provenance](PIPER_AVATAR.md) |

Three measured encodes per bitrate-mode pair are timed separately from calibration. The scorer checks dimensions, SDR tags and the exact presentation timestamp of every frame. It measures VMAF and SSIM against the prepared frames using the already qualified model `vmaf_v0.6.1` with Git blob `af0f78f261ff5c70b17a7577fdb73118444d5bcf`. Compare VMAF within each source, including the portrait case. [VMAF model](https://github.com/Netflix/vmaf/blob/a6ed0f18285cab504b779bbccb0bbaddc3bf44c2/model/vmaf_v0.6.1.json) · [Pinned probe](../../tools/oss-probes/openfilm_hd_compare.py)

## Rate and quality

| Clip | Factory x264 / NVENC video Mb/s | Rate match | Mean VMAF x264 / NVENC | 5th-percentile VMAF x264 / NVENC |
|---|---:|---|---:|---:|
| Blue sky | 8.886 / 8.718 | 1.89% gap | 96.86 / 96.87 | 89.46 / 89.42 |
| Tractor | 11.517 / 11.235 | 2.45% gap | 96.74 / 96.54 | 89.89 / 88.56 |
| Denis portrait | 0.315 / 0.270 | 14.33% gap for the timed preset | 96.80 / 86.25 | 96.64 / 67.04 |

Paired scoring found a loss above two VMAF points on 12 of 240 tractor frames and on zero blue-sky frames. The bitrate mode lost fine detail and showed blocks on the opening portrait frame. Across 20 nominal bitrate attempts, the portrait's nearest NVENC output was 0.289 Mb/s, 8.2% below the x264 payload and outside the 5% matching window. The portrait result measures rate control at the achieved bitrate.

OpenFilm CQ18 at the CPU's measured nominal bitrate used about 1.54× the payload of x264 for blue sky and 1.53× for tractor. On the Denis portrait that same approach undershot the CPU payload and scored 85.88. A separate CQ18 check at a 2 Mb/s nominal budget produced a 0.389 Mb/s stream at VMAF 96.75 for the portrait, close to the CPU mean of 96.80 and 23.4% larger. The 5th percentile was 95.69 against 96.64 on CPU.

| Clip | Interleaved median x264 / NVENC | Speed multiplier |
|---|---:|---:|
| Blue sky | 15.562 / 6.313 s | 2.47× |
| Tractor | 20.531 / 9.547 s | 2.15× |
| Denis portrait | 3.765 / 2.453 s | 1.53× at the achieved bitrate |

After the GPU became available, an interleaved timing pass alternated CPU and NVENC and rotated the source order through three rounds. Each repeat reproduced the SHA-256 of its corresponding measured output. The GPU reported 2–9% utilization at the edges of the CPU timing samples. The receipt includes both the initial grouped measurements and the interleaved timings. Edge decoded all ten outputs and sought to 7.5 seconds in each. The observed performance covers Windows, an RTX 3060 Laptop GPU on driver 621.47, and the recorded FFmpeg build. The previous WSL result covers the 480-square pilot.

Keep x264 for Review masters. For separately versioned previews, test OpenFilm's hardware path against an explicit quality target and validate its rate control on the content used by that workflow.

## Reproduce

Use the source files and hashes in the [receipt](OPENFILM_HD_BENCHMARK_20261211.json). Run on Windows with the existing Factory Python environment, Node and the installed FFmpeg with NVENC and libvmaf. Assign an empty scratch database directory to `FACTORY_DATA_DIR` and initialize it with `python -m factory.cli db upgrade`. Keep the normal Factory GPU lock name. Set `PYTHONPATH` to the repository root and run:

```text
python tools/oss-probes/openfilm_hd_compare.py --ffmpeg <ffmpeg.exe> --openfilm <encoders.mjs> --model <vmaf_v0.6.1.json> --output <new-folder> --gpu-data <scratch-data-dir> <blue.webm> <tractor.webm> <Denis-master.mp4>
```

If another job holds the GPU, the comparison saves the completed CPU measurements. Add `--resume` with the same arguments to complete the deferred GPU measurements without rerunning the CPU controls. The additional portrait scan varies only the bitrate supplied to the same pinned `chipDelivery` helper. Its exact nominal and actual rates are in the receipt.
