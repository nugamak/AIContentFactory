# Verified local connections · 21 December 2026

[Reproduce](../../tests/acceptance_daily_connections.py) · [machine receipts](DAILY_TOOL_PORTS_RESULTS.json) · [shared §H](https://github.com/nugamak/AIContentFactory/blob/f399e715578b75c7e034f27da8fc70b83faf24f0/docs/WORKFLOW_CONTRACT.md) · [progress](AUTONOMOUS_STATE.md)

## What ran

One owned, generated, 15 s RU fixture. A controlled answer passes `creative.local_script.validate_shots`. An extra command is rejected. Three colour references and a four-tone WAV belong to a synthetic account. The same template, preflight and frozen packet enter Daily, the normal CPU Worker, Review and a whole approval render. The decision stays empty. This is Windows source execution with a migrated test database, real FFmpeg, in-process ASGI and a reopened app. No installed desktop, browser, model inference, user content or listening test.

| Path | Finalizer input | Actual observation | Exact Review master |
|---|---|---|---|
| [Main](https://github.com/nugamak/AIContentFactory/tree/8cd4adaa30a3e4d5923a530bd48417f342657154) | Default assembly | 48,143 B, 360 frames | `0f97c98b5641…`, 450 frames |
| [#317](https://github.com/nugamak/AIContentFactory/pull/317) v1 | Original 01MABMP1WF1NQCA4XSGBQ1QGQS | 96k, 55,493 B, three reused segments | `adbdcf6af836…`, 450 frames |
| #317 v2 | Same original | 128k, 62,240 B, three reused segments | `34120ef11ef8…`, 450 frames |

Two compatible **instances of one local backend**. In the candidate both saved versions reference the original job and SHA. Version two does not take version one as input. Observed the actual `-c:v copy` and `-b:a` arguments. Effective AAC bitrates on near-silent material are lower. All three candidate assemblies share the same 360 video packet hashes, PTS, DTS, durations and time base. All three whole renders across both runs share a different 450-packet fingerprint. Kept the original and both candidate Review masters byte-for-byte across reopen. Both replays returned the existing completed job and receipt. Foreign read returned 404. Missing rights failed with 422. No claim about cold-cache hits or voice fidelity.

One H.264 and one AAC stream each. Windows FFmpeg 9.0.2. Input mono and Review stereo at 48 kHz, decoded to mono for timing. Starts within 2 ms of zero. Durations within 45 ms of 15 s. Measured 720,000 samples in each decode, allowed one AAC frame of end padding. At 5 ms RMS resolution all four leading edges appeared at 1000, 6000, 11000 and 14000 ms within a 10 ms limit. No second onset. Fixture colour changes at 5 and 10 s. Wall times include setup and assertions.

## Replay with isolated test data

Use installed project test dependencies, Python 3.11 and a local supported FFmpeg directory. Use a disposable checkout of each recorded code SHA and copy just this PR's `tests/acceptance_daily_connections.py` into its tests directory. Start with a new test temp directory each time.

```powershell
$env:FACTORY_REQUIRE_FFMPEG = '1'
$env:PYTHON_KEYRING_BACKEND = 'keyring.backends.null.Keyring'
# Base 8cd4adaa30a3e4d5923a530bd48417f342657154
python -B -m pytest -q -s tests/acceptance_daily_connections.py::test_source_through_exact_review
# Candidate f399e715578b75c7e034f27da8fc70b83faf24f0, #317 on #315
python -B -m pytest -q -s tests/acceptance_daily_connections.py::test_same_source_connection_swap
```

These explicit acceptance probes are outside normal CI discovery. Require a pass on the right revision. The second probe skips on baseline without the endpoint and setting. UUIDs, packet IDs and encoder-dependent bytes can change. Compare the invariants within a run. Baseline passed in 53.83 s. Swap passed in 107.12 s. The separate baseline command for `tests/test_oss_reuse_inventory.py`, `tests/test_atomic_and_process.py`, `tests/test_daily_assembly.py::test_click_replay_concurrency_explicit_recovery_and_dispatch_validation` and the swap had 11 passes and one expected skip. The [primary recovery tests](https://github.com/nugamak/AIContentFactory/blob/f399e715578b75c7e034f27da8fc70b83faf24f0/tests/test_edit_workflow.py) own interrupted leases, revocation and cancellation. The OSS probe covers re-opening, replay and the final bytes.

## Separate read-only MCP experiment

Run `python -I -B tools/oss-probes/receipt_transports.py` only in the [previously qualified](OSS_RANKS_47_TO_50_20261213.md) Python 3.11 environment with MCP 2.3.0 (MIT SDK at [2118f14](https://github.com/modelcontextprotocol/python-sdk/tree/2118f14f8a19bc158d8a1cf90af58d85d187f849)). No dependency added to KadrDeck. The [fixture](../../tools/oss-probes/receipt_transports.py) launches its own static stdio server in an empty directory and an ephemeral loopback Streamable HTTP endpoint. Only an opaque synthetic ID and digest go in. Only a fixed 22-byte fixture's digest and size come out. The fixture never receives a path, account, token or media.

Both transports passed in SDK legacy client mode. Each found one tool and returned the expected projection. Each refused four bad inputs remotely. The test rejected two altered catalogues and five invalid local requests. **The fixture SDK accepted an extra inert argument on both transports.** The client must project a closed set of allowed keys and validate response types, account grants, size and digest independently. Do not equate discovered schemas with execution authority. No server install, remote OAuth, general tool execution, real media transfer or production MCP adapter was tested.

## Capability and handoff map

| Existing boundary | Port, execution and constraints | Decision |
|---|---|---|
| [Daily](../../factory/backend/services/daily_assembly.py) + #317 | `factory.tools/1` revision 1. `daily.finalize`, ffmpeg-aac96 or ffmpeg-aac128. Account, no remote auth, CPU queue, cancel, mux timeout 60 s, USD 0 external. Input `source_job_id, source_sha256`. Output `sha256, size_bytes` projected from completed receipt. | REUSE §H. Validate closed schemas and current capability hash. The main team owns registration. |
| [Chat registry](../../factory/backend/ai/registry.py) | Mock requires explicit enable. Compatible HTTPS uses a configured instance and key. Chat request → typed result. Price, cancellation and availability depend on route. | REUSE. Native OpenAI, Claude and Gemini routes remain unqualified here. Reject HTTP loopback under this contract, including default Ollama or LM Studio endpoints. Never fall back silently. |
| [Local writer](../../factory/backend/creative/local_script.py) | Allowlisted local llama.cpp binary and model, managed server, seed, deadline and cancellation. Typed plan draft for validation. No service fee. | REUSE installed approved Qwen profile. This run exercised only the validator. |
| [ComfyUI](../../factory/backend/services/daily_comfy.py) and [recovery](../../factory/backend/creative/comfy_recovery.py) | Local managed job → image or video asset with provenance. GPU gate. Cancellation, node support and version depend on preset. | REUSE approved profiles. Reconcile saved prompt IDs before retry. #316 motion trial stays separate. |
| [Replicate](../../factory/backend/creative/replicate_result.py) | Authorized remote prediction, account token, asynchronous ID, bounded fetch → checked video. Live cost and remote cancellation UNKNOWN. | CONNECT only with grants, price and reconciliation. No paid calls here. |
| [Piper](../../factory/backend/avatar/piper_speech.py) and [ASR](../../factory/backend/asr/faster_whisper_backend.py) | Text and cleared voice → WAV. Audio and existing weights → timed transcript. Local jobs, no vendor fee. Verify model, speaker, resource and stop behavior by profile. | REUSE. Do not turn diagnostics into edits. |
| [Scoped skill](https://github.com/nugamak/AIContentFactory/pull/308), MCP and generic callbacks | A versioned edit proposal, fixed read or correlated event has no authority to open arbitrary programs or network targets. Auth, price, retries and cancellation for new services UNKNOWN. | ADAPT a single trusted port at a time. No generic webhook receiver or second executor. |

UI consumes the main catalogue by account. For example, show `daily.finalize / ffmpeg-aac96 / READY / 0 USD external`, then Save version, separately Run, then the returned job state, then Open exact Review. A changed capability requires a new check. A missing grant blocks the action. Never show a queued job as a master or a local ready state as delivered. Correlate existing entry, account, workflow version/hash, run job, node, source and result, granted rights and event/attempt. Retain the old version and error. Unknown external outcomes require reconciliation. Do not project secrets, arbitrary URLs or commands. The primary team owns Control Center and installed acceptance. Design consumes the same state.

Original fixtures and probes only. No FFmpeg binary, model, font, SDK, third-party media or commercial material redistributed. [Distribution constraints](OSS_LICENSE_AND_MODEL_RIGHTS.md) still apply.
