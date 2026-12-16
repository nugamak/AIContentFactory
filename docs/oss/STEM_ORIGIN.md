# Local stem provenance at source import

This opt-in path records the relationship between one exact video and three production tracks. The ordinary account import still requires rights and queues the original mix. The receipt gives no license, permission to publish, speech label, cut decision or authority to hide a Review warning.

## Operator procedure

1. Obtain the exact source MP4, three unmodified FLAC tracks and an export manifest from a known producer. Obtain the SHA-256 of the **exact manifest bytes** independently from a trusted production record. If the only available checksum came in the same folder, use ordinary import. Never sign off a manifest by computing its digest from the delivery alone.
2. Before the first import, place `origin.json`, `dialogue.flac`, `music.flac` and `sfx.flac` under `<data>/media/<account ULID>/stems/<video SHA-256>/`. Use the intended account ID, never its display name. Keep the delivery stable while checking it. Keep the video outside this directory.
3. In the existing optional ASR environment, run the command below with absolute local paths. The optional libraries decode audio offline. No model or speech recognition is used. A successful registration publishes a single non-overwriting receipt under `<data>/stem-approvals/<account ULID>/<video SHA-256>.json`. Keep that directory under operator control, separate from delivery and uploads. Never copy a receipt from the producer. Do not retry a collision by overwriting the entry.
4. In the account overview, upload the same video, give the usual rights evidence and start S1. A registered match shows an import notice. A rejected or incomplete delivery uses ordinary processing with an unverified notice. With no delivery or registration the response stays unchanged. The notice describes the first import, including on request replay. It is shown with the run just started in this view. The durable snapshot lives in `SOURCE_LOCAL.producer.stem_origin`. Existing sources retain the original snapshot, even when the operator confirms the rights again. There is no retroactive binding.

```powershell
python -m factory.backend.pipeline.register_stems --data-dir "<absolute data directory>" --account-id "<account ULID>" --source "<absolute source.mp4>" --manifest-sha256 "<independently obtained lowercase digest>"
```

The producer's UTF-8 manifest has exactly these fields. Replace placeholders with lowercase 64-hex SHA-256 values of whole files. The sample count is per channel. IDs are 1–96 ASCII letters, digits, dots, underscores or hyphens.

```json
{
  "profile": "linear-flac-48000-stereo-v1",
  "issuer": "studio",
  "export_id": "release-1",
  "source_sha256": "<video digest>",
  "samples": 480000,
  "tracks": {
    "dialogue": "<dialogue digest>",
    "music": "<music digest>",
    "sfx": "<effects digest>"
  }
}
```

## Verification boundary

- Registration accepts one video at index 0 and one FLAC stream at index 1 in an MP4/MOV container. The three roles must have distinct hashes. Each has a single FLAC stream. All begin at zero. The decoder must yield continuous stereo frames at 48 kHz on a 1/48000 clock, in packed 32-bit samples aligned to 24-bit precision. Limits are 600 seconds, 100 MiB per media file and 4 KiB for the manifest. No channel remapping, clock repair or gain fitting. The offline residual array uses eight bytes per stereo frame.
- For every sample in each channel, the absolute difference between the mix and the sum of dialogue, music and effects must be at most two 24-bit units. That allows half a unit of rounding per signal. The sum cannot distinguish a role swap. Only an independently authenticated role map can do that. Mastered, compressed, multitrack or offset deliveries outside this narrow profile should use ordinary import.
- Registration verifies the bytes before decoding. On creation of a new source, the server rechecks the account, source, approval, manifest and every role digest outside the database transaction. Upload requests cannot set the pin or submit paths. Only the status goes back to the UI. Current use is evidence only. A future reader must reopen and verify all current bytes, compare the snapshot, check source, run, rights and edit lineage again and keep existing warnings on any uncertainty.
- The trust anchor is the operator's independent digest and locally protected registry. The command cannot authenticate a dishonest issuer or detect an operator trusting a forged replacement manifest. This version offers no publisher signature system, automatic enrollment, third-party stem separation or protection against a writer controlling the application data directory. Removing an approval does not rewrite a historical import.

## Windows evidence, 2026-12-16

Local research used the pinned [CineAudioDB release](https://huggingface.co/datasets/disco-eth/cineaudiodb/tree/63581980aeee6ac700deef4a5d0e14a4a437aea2) and its [attribution and restrictions](https://huggingface.co/datasets/disco-eth/cineaudiodb/blob/63581980aeee6ac700deef4a5d0e14a4a437aea2/NOTICE.md). The release's per-file hashes anchored a local test manifest. The issuer and MP4s were test fixtures. Each carrier used black video and the exact FLAC audio by stream copy. No studio signed these test containers. The two productions use different assembly methods. They share a dataset. The Russian material carries CC BY-SA 4.0 obligations and the second control CC BY 3.0. Embedded audio may have additional restrictions. No audio or video is distributed here.

| Delivery | Stereo frames | Maximum absolute error in 24-bit units | Frames above two | Import |
| --- | ---: | ---: | ---: | --- |
| film_08 Russian linear | 5,460,032 | 1 | 0 | RECORDED |
| film_04 reconstructed linear | 9,272,000 | 2 | 0 | RECORDED |
| film_04 production mix | 9,272,000 | 9,164,891 | 9,234,161 | UNVERIFIED |

Independent FFmpeg decoding confirmed the full residuals. The same-duration production mix failed even with a matching test manifest. For each linear case the independent pin caught a swap with rewritten local hashes. A sum-only control would have accepted both. A one-sample dialogue displacement with length held constant failed even with a fresh test pin. Cross-account receipt copies, a missing effects track and mid-check revocation failed as well.

Three isolated HTTP imports through the real prepare job produced exactly the same 16 kHz PCM as decoding each original mix separately. Reopening the API and repeating the original key produced one source, one run and one initial job per case. Model activation used fixture files. The test stopped at queued transcription. Chrome displayed the positive and negative notices with rights confirmation still required. Human listening and actual producer onboarding remain open.

Run `python -m pytest -q tests/test_stem_origin.py tests/test_pipeline_ingest.py` with FFmpeg on the Factory search path. The synthetic displacement test uses the optional ASR environment. Core tests run without it. The Playwright replay case is in `frontend/e2e/ingest.spec.ts`.
