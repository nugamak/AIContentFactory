# fframes and Factory FFmpeg on the same bilingual clip

## Source reviewed

The upstream pin is `dmtrKovalenko/fframes@7be934292534c0e4c0e9deb44a2467dc935643d2`. The isolated harness called `MediaDirectory::process_media_source_with_options`, `Frame::get_synced_video_frame`, `Captions::from_media`, the CPU renderer and the native libx264 encoder. Factory supplied its existing `review/captions.py` ASS serializer (Git blob `5fd952fc5ebeb2e634eeed640a089e476bde14e8`), the pinned Inter Regular font and the FFmpeg/libass path. The probe adds an FFmpeg PNG overlay to that path and keeps the original size, frame rate and AAC. This measures rendering and muxing under matching settings. The product's normal Review export also handles resizing and audio normalization.

Use the MIT fframes code under its notice terms. FFmpeg and libx264 builds have separate terms. The probe links the upstream portable FFmpeg 9 build with `libav-agree-gpl` and Ubuntu's x264 ABI 163. Factory's Inter 4.1 copy uses SIL OFL 1.1. The media came from the earlier Factory Denis/Joe fixture and the team's diagnostic PNG. No upstream template assets, model weights, paid providers or redistributed binaries were used. [Upstream source and license](https://github.com/dmtrKovalenko/fframes/tree/7be934292534c0e4c0e9deb44a2467dc935643d2) · [Caption modes](https://github.com/dmtrKovalenko/fframes/blob/7be934292534c0e4c0e9deb44a2467dc935643d2/fframes/src/captions/render.rs)

## Runtime tested

The [structured receipt](FFRAMES_PAIRED_20261211.json) contains the input and MP4 checksums, timings and per-frame checks. Both paths consumed the prior 9.5 s, 360×640 Denis/Joe cut, two RU/EN SRT cues, the same Inter font and the same RGBA PNG. Factory serialized the SRT cues to ASS with its existing outward centisecond quantization. fframes consumed WebVTT with the source millisecond timestamps. Both MP4s used H.264 High, CRF 20, `medium`, GOP 60, two codec threads, limited BT.709 `yuv420p` and the original AAC packet stream. The fframes input was one encoding segment. The trial ran in Ubuntu 26.04.1 under WSL2 on the same i7-10870H, with the same four logical CPUs available to each path. The system FFmpeg was 8.0.1 with x264 ABI 165 and the native fframes build used FFmpeg 9 with x264 ABI 163. Timing includes loading inputs, encoding and writing the final MP4, including the AAC copy remux in the fframes path. One warm-up per path preceded five timed pairs with alternating order.

| Check | Factory FFmpeg | fframes CPU |
| --- | ---: | ---: |
| Median time to MP4 | 1.2161 s | 2.1085 s |
| Time range | 1.1982–1.2776 s | 2.0721–2.3553 s |
| Video frames / duration | 285 / 9.500 s | 285 / 9.500 s |
| AAC packets preserved | 447, identical SHA-256 | 447, identical SHA-256 |
| Background PSNR vs. source, 15 samples outside overlays | 47.978 dB | 42.680 dB |
| Interior graphic RGB error vs. alpha formula, active samples | 0.580 / 255 | 0.967 / 255 |
| Standalone PNG alpha mismatches vs. input | 0 pixels | 0 pixels |
| Standalone PNG center RGBA | 227, 55, 61, 128 | 227, 56, 62, 128 |

fframes took 1.73× the Factory baseline. Its median before the AAC remux was 1.9814 s. Different codec builds and the additional RGB conversion are part of the measured paths. The test does not isolate a codec or predict throughput at production resolution. Both paths composited the graphic on sampled boundary frames 30 and 90. Frames 29 and 91 stayed visually clear of it. Both retained independent PNG transparency; the final H.264 MP4s bake in the graphic.

Both captions were legible on the contact sheet. The fframes layout used larger glyphs, tighter word spacing and different line breaks. The background PSNR measures source preservation outside this area. Factory displayed the first cue at frame 9 (0.300 s) because ASS rounds the 0.309 s start down. fframes displayed it at the first in-cue sampled frame, frame 10 (0.333 s). The tested samples around the first end and the second start/end agreed. The native fframes run needed `compile-time-svgtree` for dynamically decoded video and an explicit transparent background for the isolated PNG. The initial runtime-SVG probe decoded the source frame but omitted it from the composition. That diagnostic run is excluded from the table.

Karaoke also ran on the same RU/EN text and clip. The SRT contains phrase timestamps only, so the diagnostic JSON divides each cue evenly over its words. RU highlight pixels rose from 50 to 451 to 2,565 in frames 12, 27 and 140. EN highlight pixels rose from 211 to 1,204 to 2,325 in frames 162, 213 and 277. The samples immediately outside the cues contained zero highlight pixels. This confirms animated rendering of both scripts with supplied timings. Qualification of speech synchronization needs real word timestamps.

## Factory integration decision

Keep the existing FFmpeg compositor and exporter for this workflow. The paired test provides no speed or alpha advantage for replacing it. Retain `TEST_FIRST` for the optional karaoke layer fed by Factory's actual word-timed transcript. Before adopting that component, qualify one exact-timing transcript, native Windows with this fixture, and the delivery format in a desktop editor. Upstream Windows frame E2E passed on the pinned commit. The matched local test used WSL2 and standalone RGBA PNG, with no animated overlay import into an editor. The experiment is `RUNTIME_TESTED`; Factory gains no integrated feature from this audit. [Pinned Windows upstream E2E](https://github.com/dmtrKovalenko/fframes/actions/runs/48439085593/job/148785642775)
