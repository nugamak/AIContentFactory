# Cinematic Production fixture

## Scope and trust boundary

One fixed, original geometric shot on Windows. The source screenshot was unavailable to this exercise. We used the owner's description of color markers. Nothing was inferred about another creator's prompts. The renderer is local. The downstream video adapter echoes bytes for testing. No inference, payment, account link, approval or publishing.

- [Reference board](REFERENCE_BOARD.md) and [editor cards](EDITORIAL_PROMPT_COMPATIBILITY.md) supply the checked account, character, roles, action and original language. Reopen the exact plan before binding the output. Camera and light are real local fixture settings. Model support would have to be checked separately.
- The [Blender bridge](https://github.com/ahujasid/mcp-for-blender/blob/4cae3ff6fd797c89a04a954a27f837d7dbcebc78/src/blender_mcp/server.py) exposes Python execution inside a live application. Its [GPL v3 license](https://github.com/ahujasid/mcp-for-blender/blob/4cae3ff6fd797c89a04a954a27f837d7dbcebc78/LICENSE) applies separately. Inspected only, no server started and no bridge code copied. Preserve the [MCP receipt experiment](DAILY_TOOL_PORTS.md) for a future narrow, capability-verified tool.
- For this test use the [CLI guard](../../tests/acceptance_blender_offline.py) with the previously installed Blender 5.3.0, build 02f0899d78e3. Local --help confirmed background, factory startup, offline mode, disabled auto-execution and a nonzero Python error exit. An explicit local binary path and pinned binary SHA are required. The executable and fixed [geometry script](../../tools/oss-probes/previz_geometry.py) are trusted lab inputs. No paths, tool calls or executable instructions come from the plan. Unrecognized direction is rejected. No project or plug-in import.
- The lab starts a separate process with temporary profile paths, restricted environment, CPU Cycles with four threads, a 650-second process timeout, 128 MiB scratch-frame cap, file-only decoding and a final pilot limit below 4 MiB. This is not an OS sandbox. No production cancellation or GPU scheduler hook was added. A future adapter must bind the host's approved binary and script digests, lock scratch paths, honor job cancellation and check permissions immediately before handing off any artifact.
- Creative Library retains the source media. The manifest contains only scoped identifiers and hashes. The mock registry selects either of two instances of a single echo class. The identical envelope is required across routes. A text-only ReplicateWan route is explicitly refused. The two markers identify a fictional traveller and parcel. Lighting and finish are two differently labelled style references. There is no separate backend lighting role. Source palette and rendered pixels differ under lighting. A newly authorized adapter would have to project and verify each slot.

## Optional provider assessment

The [fal reference-video endpoint](https://fal.ai/models/bytedance/seedance-2.0/reference-to-video/api) publishes the specific ID `bytedance/seedance-2.0/reference-to-video`. This is a documented candidate, separate from the existing Ark profile labels. No claim of Seedance 2.5 eligibility. Account availability and region are unknown. The following limits are a documentation snapshot, not an enabled provider.

| Input | Documented envelope | Fixture |
|---|---|---|
| Images | ≤9, up to 30 MB each, PNG supported | 5 owned PNGs with stable @Image slots |
| Video | ≤3 MP4 or MOV files, total 2–15 s and under 50 MB. Approximate size guidance starts at 640×640. | One 640×640 MP4, 5 s |
| Audio | ≤3 MP3/WAV, ≤15 MB each, combined ≤15 s. Visual reference required. | One 5 s WAV guide, separate from master timing marks |
| Combined | ≤12 files. Output duration auto or 4–15 s, square supported. | 7 inputs, requested 5 s square |
| Transfer | Server-side API key and [SDK upload or reachable media URL](https://fal.ai/docs/documentation/model-apis/fal-cdn) | No key, SDK transfer or upload. Local paths are not remotely usable. |

At review time the endpoint listed USD 0.0086016 per 1,000 video tokens with video references at 480p–1080p. Usage rules can include reference duration and minimums. A request total is UNKNOWN. Actual external cost is zero. Before any future attempt require an authorized account, a rights decision for every transfer, a checked cost ceiling and explicit budget. The [queue contract](https://docs.fal.ai/model-apis/model-endpoints/queue) returns a request ID. Persist that before polling. Distinguish queued, running, completed and reconciled outcomes. Cancellation can race with completion. Disable retries explicitly (X-Fal-No-Retry) and never resubmit on an unknown result. These are proposed gates only.

## Replay and evidence

```powershell
$env:FACTORY_REQUIRE_FFMPEG = '1'
$env:KADRDECK_TEST_BLENDER = 'C:\path\to\qualified\blender.exe'
python -B -m pytest -q -s tests/acceptance_cinematic.py
```

This opt-in test needs temporary paths, existing test fixtures, #318 helpers and NumPy. Without an explicit Blender binary it skips. Normal CI does not render this scene. The sample [manifest](CINEMATIC_SAMPLE.json) includes no external URLs or executable data.

On Windows the two parts of [acceptance](../../tests/acceptance_cinematic.py) ran separately against #323 `163221b0d6db2ae9469c7c438e503a992fbc5cda`, adding the probes and #318 acceptance helpers. First a local Blender run from the exact frozen Creative Library plan, then a deliberate restart on a SQLite backup of that same test DB with the guide and receipt. The one-command path above combines the two steps in one test. No second successful Blender render was needed.

1. The first 80-frame render finished, but viewport material colors were missing from Cycles. Its gray output `fce8a4493dc3aa8966a8b4e49ad5b697493d2ce107c6491035e2e1728ba8b2de` failed the added marker check. Setting actual shader inputs produced the color guide. Rendering plus encoding took 511.17 s. The 5 s 640×640 guide contains 80 H.264 frames at 16 fps. It is a slow CPU compatibility check, unsuitable as a throughput estimate. The installed Blender warned about use_nodes changing in a future release. Keep this script pinned to 5.3.
2. The trusted fixture pins one exact account, plan revision, scene, character version, role, content, uploaded evidence and labels. Verify the actual ffprobe streams, original bytes and checked ShotPlan before assembling it. All 14 envelope mutations, two invalid blob sets and the text-only route were refused before an echo. The echo class performs an immutable fixture comparison. It is not a general validator for untrusted packets. No account keys are passed to Blender or the mock.
3. The original, unchanged guide is the mock return. The existing Creative Library accepts it with the synthetic OWN evidence. Daily rejects a stale direction and exposes the take only on shot 2. Repeating the grant or assembly request returns the same result. [Daily and Review](../../tests/acceptance_daily_connections.py) use the ordinary workers, ASGI receipt and exact artifact. The 15 s assembly has 360 video frames. The 15 s Review MP4 has 450 and stereo AAC. The timing marks in both decoded tracks remained at 1000, 6000, 11000 and 14000 ms within 10 ms. The video guide is silent. The WAV in the packet serves only as a rhythm reference. No speech or creative quality claims. Foreign access returned 404. No decision.
4. Comparison uses the centered square, scaled to 256×256, and max absolute centroid error per axis. The threshold is five pixels at 5, 7.5 and 9.9375 seconds. The assembly's pixel format metadata transition reinitialized FFmpeg's filter graph. Local frame indices selected 9.9375, 12.4375 and 14.875 s. Absolute 16 Hz PTS fixed the probe, leaving the underlying video alone. Max errors were 0.48 px for the assembly and 0.66 for Review. The second restart and assembly produced the same master bytes. These measurements establish time and marker continuity only.
5. The next host task is an opt-in connection capability and versioned artifact resolver for each input role. Display requested and actually supported slots, rights, verified local preview, simulated return and exact Review location separately. Never silently replace a video reference with text, drop an input, or infer a real generator result from the echoed guide. No generic graph execution, external eligibility or installed-app verification here.
