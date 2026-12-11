# OSS audit intake and Magnitude qualification

Factory baseline `cd2947c01aea5d8b9c3f15ce8e52c59ccc119265`. The [evidence receipt](AUDIT_INTAKE_AND_MAGNITUDE_20261211.json) records the source snapshots, exact filters and included Git blobs, public map digest, GGUF metadata and Windows GPU job results.

## Intake tools

| Tool | Decision and scope | Provenance |
|---|---|---|
| Gitingest | **ADOPT** for local extraction. The original Python library produced two digests on Windows 11 / CPython 3.11 in a separate environment, with no model or GPU requirement. | [MIT source release v0.3.1](https://github.com/coderamp-labs/gitingest/tree/45b068bd5e650ac99f99b26f0767c825f8c5ce95) · [PyPI distribution](https://pypi.org/project/gitingest/0.3.1/) |
| GitDiagram | **ADOPT** as a supplementary public map. The cached Markdown artifact is fetched by GET from Windows. The source does not establish a deployed build or upstream commit for the generated map. | [MIT tool pin](https://github.com/ahmedkhaleel2004/gitdiagram/tree/c816410644459e38a52a768825d42f61483d9845) · [Markdown formatter](https://github.com/ahmedkhaleel2004/gitdiagram/blob/c816410644459e38a52a768825d42f61483d9845/legacy/src/features/diagram/markdown.ts) · [Public map](https://gitdiagram.com/magnitudedev/magnitude.md) |

Both licenses permit commercial use of tool code subject to their notices. The formats and code licenses do not change the terms of any source project, model, asset or hosted service. Factory imports the installed Gitingest module for intake and reads GitDiagram output. It does not vendor either project. The upstream GitDiagram MCP route was inspected as another public read path. Direct Markdown covered this task, so no client registration or remote generation was needed. [Pinned MCP route](https://github.com/ahmedkhaleel2004/gitdiagram/blob/c816410644459e38a52a768825d42f61483d9845/legacy/src/app/mcp/route.ts)

Run the [audit intake utility](../../tools/oss-probes/audit_context.py) from a shell. The qualification used the official wheel with SHA-256 `8143a5e6a7140ede9f680e13d3931ac07c82ac9bd8bab9ad1fba017c8c1e8666`. The commands below show a shorter source selection. Use the receipt's full `include`, `exclude` and `max_file_bytes` fields to reproduce each digest.

```powershell
uv venv --python 3.11 data/oss-audit/venv
uv pip install --python data/oss-audit/venv/Scripts/python.exe gitingest==0.3.1
$auditPython = 'data/oss-audit/venv/Scripts/python.exe'
& $auditPython tools/oss-probes/audit_context.py local --checkout . --sha cd2947c01aea5d8b9c3f15ce8e52c59ccc119265 --include 'factory/backend/creative/local_script.py' --include 'tests/test_local_script.py' --output data/oss-audit/factory-context
& $auditPython tools/oss-probes/audit_context.py public-map magnitudedev/magnitude --sha 4df9fb680431bff13e954a5ccfa5dddc2f5b8a7c --output data/oss-audit/magnitude-public-map
```

Pass the existing local checkout and a full available commit SHA. Git reads regular blobs at that commit, including when a tracked file has a dirty worktree copy. Explicit source includes and optional excludes are case-sensitive. The filter excludes credential and configuration paths, DBs, logs, media, model weights, environment/dependency trees, links and non-source formats. Credential signatures are a supplementary filter. Keep each selection limited to reviewed source modules, dependencies and tests. The local ingestion phase rejects network and child processes and omits the optional network-backed token estimate. The two raw digests stay in ignored local output. Only the receipts with paths, sizes and hashes are committed. The map command asks GitHub to confirm the exact external public slug and denies the Factory slug.

The Magnitude digest has **42** selected files and **6,374** outside the filter. Factory's existing checkout produced **22** selected files and **744** outside. Both staged file lists matched the rendered digest file lists. The public map dated December 9 helped locate the model slot and residency controller. Its links point at the moving default branch. The findings below use the pinned source tree. Preparing a digest or receiving a diagram records intake. The files read, a component run and a working Factory feature have their own evidence.

## Magnitude decision

**DEFER native provider adoption.** The current public source is `4df9fb680431bff13e954a5ccfa5dddc2f5b8a7c`. Magnitude's engine and service are Apache-2.0. Upstream describes a Windows x64 runtime with CPU and several GPU backends. Resource needs depend on the exact model and on how its weights are spread across VRAM, RAM and disk. GGUF quantization and model terms remain separate qualification items. [Pinned README](https://github.com/magnitudedev/magnitude/blob/4df9fb680431bff13e954a5ccfa5dddc2f5b8a7c/README.md) · [Engine license](https://github.com/magnitudedev/magnitude/blob/4df9fb680431bff13e954a5ccfa5dddc2f5b8a7c/LICENSE)

Read the headers of the two installed text GGUFs before attempting Magnitude. Factory's Qwen3 8B file is 4,669,552,000 bytes, GGUF v3, Q4_K_M and `general.architecture=qwen3`. Its complete SHA-256 matches Factory's pinned adapter. The local 14B file is also GGUF v3, Q4_K_M and `qwen3`. The other GGUFs found are video transformer and text-encoder assets for the video workflow. The 8B model card declares Apache-2.0 for the exact published revision. The 14B file was inspected as an alternative architecture candidate and was ruled out before its model and commercial rights qualified. [8B model card](https://huggingface.co/DavidAU/Qwen3-8B-Hivemind-Instruct-Heretic-Abliterated-Uncensored-NEO-Imatrix-GGUF/tree/97773734e46b47752fa87dbdc222c2d6213c96c6)

The family contract matches an exact architecture string. The registry includes `qwen35`, `qwen35moe` and `qwen4exp`, and the classifier returns `UnsupportedReason::Architecture` for `qwen3`. The source's Qwen3 chat template in schema tests demonstrates formatting and constraints separately from loading Qwen3 weights. A native same-file A/B run was therefore ineligible. Cold and warm Magnitude timings, RAM, VRAM and RU/EN output quality for Daily, ShotPlan and transcript analysis have no measurements in this trial. The earlier codec and llama.cpp helper checks in [the December 10 trial](REUSE_TRIALS_20261210.md) remain component evidence. [Classifier](https://github.com/magnitudedev/magnitude/blob/4df9fb680431bff13e954a5ccfa5dddc2f5b8a7c/inference/engine/src/families.rs#L53-L82) · [Family contract](https://github.com/magnitudedev/magnitude/blob/4df9fb680431bff13e954a5ccfa5dddc2f5b8a7c/inference/engine/families/contracts/src/family.rs#L98-L107) · [Registry](https://github.com/magnitudedev/magnitude/blob/4df9fb680431bff13e954a5ccfa5dddc2f5b8a7c/inference/engine/families/registry/src/lib.rs) · [Schema tests](https://github.com/magnitudedev/magnitude/blob/4df9fb680431bff13e954a5ccfa5dddc2f5b8a7c/inference/engine/chat/tests/schema_constraints.rs#L61-L86)

The most useful component found is the residency controller's release sequence. It waits for the worker process after a shutdown acknowledgment, bounds teardown, and gives the OS time to report reclaimed memory if the next load reports insufficient memory. The device-lock file confirms an in-process reservation for an idle resident, while Factory already coordinates GPU use across workers and services with queue leases and a Windows mutex. Use the upstream release sequence as a reference if a persistent text slot becomes useful. This trial retains Factory's existing llama.cpp routing and application validators for the saved packet, three-shot shape and Russian dialogue. A future adapter must preserve those checks and prove content quality, including for ShotPlan and transcript-specific requirements, even when the provider offers `strict: true`. [Worker release](https://github.com/magnitudedev/magnitude/blob/4df9fb680431bff13e954a5ccfa5dddc2f5b8a7c/inference/service/server/src/residency/controller.rs#L1210-L1263) · [Device lock](https://github.com/magnitudedev/magnitude/blob/4df9fb680431bff13e954a5ccfa5dddc2f5b8a7c/inference/service/server/src/device_lock.rs#L8-L61) · [Factory adapter](../../factory/backend/creative/local_script.py)

## Native Windows control: llama.cpp to ComfyUI

Used a freshly migrated scratch DB, the Factory `JobQueue`, two one-job `Worker` instances and `JobContext.gpu` with the shared `AIContentFactory.GPU0` mutex. Diagnostic handlers used the product llama.cpp `open_server` and loopback `Comfy` client. The first job verified the exact GGUF and HTTP model alias, then waited for the child to exit. The second took the same GPU mutex, applied the Daily ComfyUI admission threshold and submitted `EmptyImage → SaveImage` to pinned ComfyUI, with no weights or custom nodes. ComfyUI detected CUDA and saved a 64×64 PNG. Both Factory jobs finished on attempt 1 and ComfyUI's queue was empty on exit.

| Observation | Result |
|---|---:|
| Factory llama.cpp time to healthy, including pin checks | 31.094 s |
| Board VRAM used before / loaded / after child exit | 637 / 5,804 / 637 MiB |
| Board VRAM reclaimed at child exit | 5,167 MiB |
| Board VRAM free at ComfyUI admission / required | 5,358 / 3,584 MiB |

This diagnostic verifies resource handoff and a real ComfyUI request. It uses a model-free smoke workflow rather than the full Daily video graph. The exact [job IDs, events and artifact hash](AUDIT_INTAKE_AND_MAGNITUDE_20261211.json) are preserved. Twenty-eight targeted tests passed for the existing local script, GPU lock, Daily ComfyUI and recovery paths.

Reopen Magnitude when this pinned model becomes supported or another already approved compatible GGUF is available. If benchmarking another model, use its exact hash with both engines and record that run separately.

## Next backlog probe: Scene and stage framing

The [December 10 dolly-zoom probe](REUSE_TRIALS_20261210.md#p4--scene--adapt) already exercised Scene's 16:9 optics and compared the projected height with an actual compiled Factory shot for all three active gates. This follow-up reused those gate measurements and the Three.js 0.187.0 version already installed in Factory's pose tooling. With a fixed 89 mm lens and 4.6 m working distance, the lamp marker 0.65 m off-axis had a normalized horizontal coordinate of 0.69867 in 16:9, 1.86312 in 9:16 and 1.04801 in 1:1, where the edge is at 1. The target stayed centered and the point behind the camera stayed excluded in all three views. The current stage already draws the horizontal field of view. A candidate improvement is an explicit marker-level framing hint using the existing gate and stage data. Bounds and height for complete cast or prop framing are a separate problem. [Scene rig](https://github.com/p10node/scene/blob/643bd4c62cd939c9cdd7315838cac0a3b002673f2055e91237692d7f14659d2f/src/engine/rig.ts) · [Three.js projection reference](https://github.com/mrdoob/three.js/blob/r187/src/cameras/PerspectiveCamera.js)
