# Real inference and media results · 2 December 2026

## Local speech

Both platforms produced 22,050 Hz mono PCM 16-bit. The same fixture and profile produced byte-identical WAVs on repeat and across the tested Windows and Ubuntu packages.

| Profile | Output duration | Bytes | Windows wall | Ubuntu wall | SHA-256 |
|---|---:|---:|---:|---:|---|
| espeak-ru/1 | 4.881 s | 215,310 | 0.418 s | 0.269 s | `3aad8ccf7bf7220a3a48d61f5afde8f00a7bd5c12020f6e25154936b7e923157` |
| espeak-en-us/1 | 4.862 s | 214,480 | 0.361 s | 0.035 s | `b268cf9be008aaf477e904d31700135831399fa88c73388928d0d5d5eb2048c9` |

These are elapsed samples including process startup and local output I/O. Ubuntu timings came from consecutive invocations. The sample size does not establish a platform speed ranking.

## Text through Mark, OpenEdit and Review

Each Windows/Edge scenario saved a Tavi Character Bible revision, synthesized speech in Avatar Studio, checked the exact WAV digest attached to the job and generated a 15-second MP4. CUDA executed the heavy Mark operators. OpenEdit rendered a 1080×1920 H.264/AAC master at 30 fps. The browser played the master and approved the exact version. Local X simulation bound the same master, edit, decision, artifact and rights version. Duplicate job and publication requests returned existing IDs. Requests from another ContentAccount received 404 for the source take. The browser recorded zero off-origin requests.

| Speech profile | Mark inference | Avatar worker wall | Approved master SHA-256 | Mock receipt |
|---|---:|---:|---|---|
| Russian | 8.235 s | 17.047 s | `1632e775f6932efd315d3e52765563ea4479158e9340fb03b091b4e1fb2533c6` | `mock:X:309099860732018668` |
| US English | 8.453 s | 16.609 s | `81708212f1c5489c8ea67191331786ad853db053f9a1da4676fc574249c25da4` | `mock:X:224797362781573811` |

FFprobe verified the Russian source and both masters as 15.000 seconds, 450 frames, H.264/AAC. Source video is 540×960 and the masters are 1080×1920. Russian decoded WAV comparison at 16 kHz measured 0 ms shift and 0.99968 correlation in the master. English and Russian both have the characteristic formant sound of eSpeak. The Tavi result is stylized. Phoneme accuracy, independent naturalness scoring and photorealism are open.

Evidence relative to the original Factory workspace is under `data/oss-adoption/uat/evidence` and `data/oss-adoption/uat-en/evidence`. Each contains the WAV, source MP4, approved master, and browser JSON. Test media remains local.

## Independent editor proof

PySceneDetect ran on four original 320×180 synthetic fixtures at pinned revision facff3b7c4db4cd30ffcb7cd17a6d3262ebe2ec2, using the existing OpenCV 5.0.0 runtime in isolation. It found both known hard cuts at frames 60 and 120 and found no cut in continuous smooth bounce motion. It reported spurious cuts at frames 38, 76, 114 and 152 when a fast-moving object wrapped across the frame. The default 15-frame separation suppressed the second cut in a five-frame insert. A three-frame minimum recovered both insert cuts and retained the wraparound false positives.

Median runtime was 0.18–0.27 s per fixture across the tested settings. Process peak working set was 79,630,336 bytes. The detector remains TEST_FIRST as a Factory signal. The experiment is under `data/oss-adoption/runtime/scenedetect`. [Pinned detector source](https://github.com/Breakthrough/PySceneDetect/blob/facff3b7c4db4cd30ffcb7cd17a6d3262ebe2ec2/scenedetect/detectors/adaptive_detector.py)

The same default detector reported zero cuts on both authored Tavi source takes and both 15-second OpenEdit masters. Those are single-take negative controls. The 540×960 sources took 1.28 s each. The 1080×1920 masters took 3.70–3.89 s. The synthetic wraparound false positives still need coverage on real licensed multi-shot fixtures.
