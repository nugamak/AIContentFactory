# AutoClip 1.8.0 · preflight of a saved edit

2026-12-22 · [Measured controls](AUTOCLIP_HANDOFF.json) · [Offline projection](../../tools/oss-probes/autoclip_plan.py) · [Tests](../../tools/oss-probes/test_autoclip_plan.py)

**ADAPT the data checks. Defer execution.** KadrDeck base `a3af12f72975ffe178beae164c7b99e3da747567`. No app change, connection, external dispatcher, installed template, credentials, ASR, model, approval or publication. USD 0. No dependency added. Independent of #349.

## What was exercised

* Existing KadrDeck test harness on Windows, synthetic FEW transcript and seeded S1 state. Actual local CPU queue, FFmpeg 9.0.2 and Review ASGI TestClient. One generated 190 s clock, one account, run and item. EditDocument v2 and v3 selected words 130–135 at [49.191, 52.396) s. V3 removed [32,64) frames at 30 Hz. Native output was 97 and 65 frames at 1080×1920, one stereo AAC track each. The two jobs completed once each. Repeated saves and render requests reused IDs. Review served the pinned bytes for each, another account got 404, both masters and subtitles remained readable after v3. Zero Review decisions. No installed Factory.exe test or human evaluation.
* Isolated Python 3.11.14 with Pydantic 2.14.4, pinned [AutoClip](https://github.com/zhouxiaoka/autoclip/tree/9dc1a50966cce633acd13a97f8e6901d2c19a24d) source slices with their model definitions, helpers and MIT notice. Ran the ZIP member reader, manifest and string checks, SRT parsing and preview cue alignment, plan and Scene validation, stream clamping and the actual local trim function with an explicit FFmpeg locator. No whole-package import. No AutoClip project, template installation, renderer, template fidelity claim or full preview UI.
* The [1.7.9](https://github.com/zhouxiaoka/autoclip/blob/97b3d8d15e8e2d9fa05aab3b4f1f8122f3bdc34c/backend/services/studio/templates/style_pack.py) and [1.8.0](https://github.com/zhouxiaoka/autoclip/blob/9dc1a50966cce633acd13a97f8e6901d2c19a24d/backend/services/studio/templates/style_pack.py) pack code matched. `control_pack()` produces the original one-file ZIP, manifest v1, StyleDocument v2. Wrong format version, an unknown manifest field and a duplicate title role were refused. An added nested font field changed ZIP bytes but was ignored during validation. Keep the raw digest. A template ID or a normalized model alone cannot identify the original.
* [MIT code](https://github.com/zhouxiaoka/autoclip/blob/9dc1a50966cce633acd13a97f8e6901d2c19a24d/LICENSE) © 2024 AutoClip Team, keep the notice with any future copied code. None bundled. Original test pattern, caption metadata and recipe. Native controls use the existing [Inter 4.1 OFL 1.1](../../factory/backend/review/fonts/inter-4.1/LICENSE.txt) and existing [SubRip serializer](../../factory/backend/review/sidecar.py). ZIP names Inter but contains no fonts, posters, source video, programs or external templates. No distribution clearance for catalog assets or external binaries.

## Boundary checks

| Control | Observation | Implication |
|---|---|---|
| RU and EN second cue | Source 14.100, excerpt 2.100, shortened 0.730 s in both languages | Bind a time domain, never infer it by parsing |
| Same content, two saved edits | Native second cue 2.300 vs 1.230 s. Both swapped files parsed. The matching digest check rejected both swaps | Attach the matching clip SRT only to its master. Use source SRT for a source plan |
| Selected words on full source | Centisecond grouping initially rounded outward to 49.190 and 52.400. Inward clipping gave 49.191 and 52.396, preserving both cue texts. No cues in the first 30 s of the source | Stop on a missing expected cue. Do not start local ASR as a fallback |
| [Preview](https://github.com/zhouxiaoka/autoclip/blob/9dc1a50966cce633acd13a97f8e6901d2c19a24d/backend/services/studio/local_preview.py#L147-L240) | At the 30 s edge a 100 ms tail survived and 40 ms was omitted. A 175-character cue became 160 in the structured preview | Reject unsupported text and timing in this subset |
| [Plans](https://github.com/zhouxiaoka/autoclip/blob/9dc1a50966cce633acd13a97f8e6901d2c19a24d/backend/services/zero_key_pipeline.py#L387-L458) | One and two scene plans passed. Sum of source spans within 1 µs of the intended timeline. 490 ms scene refused | Map the existing frame cuts once, require every span ≥500 ms |
| Separate short-video control, same numeric ranges | At 51.300 s picture end with 190 s audio, [clamping](https://github.com/zhouxiaoka/autoclip/blob/9dc1a50966cce633acd13a97f8e6901d2c19a24d/backend/services/studio/render_parts/preflight_and_probe.py#L128-L144) shortened one plan and removed scene two in the other. [Validation](https://github.com/zhouxiaoka/autoclip/blob/9dc1a50966cce633acd13a97f8e6901d2c19a24d/backend/services/studio/intelligence_parts/sampling_and_analysis.py#L25-L32) passed both results | Verify video stream end before handoff. This was an isolated function control, not a rendered loss |

## Preview clock

On the clock and two native masters the upstream stream-copy path preserved all compared packet hashes (1,064 video, 1,662 audio). The PTS delta was +1024/15360 and +3200/48000 s respectively. The same 66.667 ms offset affected both streams. No relative marker drift was measured in the first 15 pairs.

| Requested [0,30) on the clock | Decoded pictures | Flash / tone onsets | Common shift |
|---|---:|---:|---:|
| Unchanged fast path | 902 | 16 / 16 | +66.667 ms |
| Copy without make_zero | 902 | 16 / 16 | 0 |
| Explicit frame and sample end, new disposable preview | 900 | 15 / 15 | 0 |

Bounded presentation duration was 30.000 s on both streams. Full decoded AAC blocks ended at 30.016 s. Re-encoding this control does not prove sample identity. The two short masters were direct trim controls, below the normal UI preview minimum. Do not replace saved masters.

## Reproduction and handoff

From the checkout in a configured KadrDeck Python environment run

```text
python -B -m pytest -p no:cacheprovider -q tools/oss-probes/test_autoclip_plan.py tests/test_review_pause_cuts.py
```

19 passed locally. This command checks the projection and native pause behavior only. CI's default tests directory does not collect the standalone probe. To reproduce the separate media control, use FFmpeg testsrc2 540×960 at 30 Hz, 190 s, a white flash and stereo 880 Hz tone for the first 100 ms every two seconds at 48 kHz. Compare the pinned `_trim_video` against the same copy without `-avoid_negative_ts make_zero`, then trim at frame 900 and sample 1440000 with reset timestamps and H.264/AAC encoding. Compare ffprobe per-stream packet hashes and PTS, then decode markers. For the shortened-picture case use `trim=end_frame=1539` and copy audio. Use a disposable directory. Raw synthetic trial IDs and exact measured spans are in the JSON.

Caller must resolve the account, permission, actual file hashes and zero-origin video extent before invoking the offline probe. Only plain captioned CENTER controls are mapped. A crop instruction is not proof of matching framing. Recompute the whole projection against trusted inputs, never trust an imported binding. Keep style ZIP, version, substitutions, font and source identities distinct. Require a permitted locally installed style matching the approved bytes before any external run. Source registration would use `prepare_media(transcribe=False, extract_keyframes=False)` with a provided SRT, verify the returned cues, then a dedicated external project ID and `render_from_plan(export_kits=False)`. The platform value is a format fixture only. Do not enable catalog synchronization, automatic fallback, publication or a new queue. Next gate for the primary team is an isolated no-network render comparing actual returned media, subtitles, crop and A/V against both native masters on these same controls.
