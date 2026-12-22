# Local model advice and offline development tools · 2026-12-22

Scope at `a3af12f72975ffe178beae164c7b99e3da747567`. [Machine record and demo responses](LOCAL_MODEL_ADVISOR.json) · [calculator](../../tools/oss-probes/model_advisor.py) · [contract tests](../../tools/oss-probes/test_model_advisor.py). No product changes, additional provider, automatic installation, inference, API expense, model download or GPU lock acquisition.

| Candidate | Decision | Evidence boundary |
| --- | --- | --- |
| [51bodila/all-uncensored-ai](https://github.com/51bodila/all-uncensored-ai/blob/ea7f78802ede280b4e619f0c4d0d1e24559a9c4e/uai/__init__.py) 0.1.0 at `ea7f78802ede280b4e619f0c4d0d1e24559a9c4e` | **ADAPT** | Ran selected pure functions in a Windows lab. Reuse explicit byte costs for context and graded explanations. Do not copy the hardware policy or register the catalog. |
| [openhackai/OpenHack](https://github.com/openhackai/OpenHack/blob/2789eadd8e41e8c15444a835f25f46a30a4cefe0/package.json) 2.1.1 at `2789eadd8e41e8c15444a835f25f46a30a4cefe0` | **REFERENCE** | Source and distribution review only. **NOT_RUN**. Six existing KadrDeck backend controls ran separately. No finding or clearance from OpenHack. |

## What changes relative to the product

[Daily preflight](../../factory/backend/services/daily_tools.py) can say FILES_FOUND for script generation. It deliberately does not claim loadability. [The runner](../../factory/backend/creative/local_script.py) checks artifact hashes and fixes one slot at 2,048 tokens. [Daily](../../factory/backend/services/daily_script.py) requests the GPU without a model-specific est_vram_mb and enters ctx.gpu() before inference. The [mutex](../../factory/backend/workers/gpu_lock.py) owns admission. Its margin defaults to 512 MiB. The [Comfy presets](../../factory/backend/services/daily_comfy.py) and [ASR profiles](../../factory/backend/asr/device.py) have separate requirements. Do not lend their estimates to the writer.

The additional probe answers whether **one verified local text profile** appears to have room now, what information is missing and which limit matters. It is not a new readiness flag or API. No power to run, install, evict, spend or switch models. [ProviderRegistry](../../factory/backend/ai/registry.py) supplies instance identity only. [Local provider IDs](../../factory/backend/ai/providers.py) are future entries, not existing chat connections. Tests build a private registry of names without executors. The real Daily worker remains separate. Never label that worker unavailable because a future registry binding is absent.

## Comparison with upstream

- [detect.finish, desktop_reserve, ollama_vram_from_ps](https://github.com/51bodila/all-uncensored-ai/blob/ea7f78802ede280b4e619f0c4d0d1e24559a9c4e/uai/detect.py#L396-L474) can aggregate same-vendor VRAM and credit Ollama allocations. [Ollama ps](https://docs.ollama.com/api/ps) describes resident models. A model being resident says nothing about permission to unload it. The probe neither refunds nor subtracts that memory again. No Ollama service queried.
- [fit.label_for and num_ctx_for](https://github.com/51bodila/all-uncensored-ai/blob/ea7f78802ede280b4e619f0c4d0d1e24559a9c4e/uai/fit.py#L55-L139) can assume a fraction of total RAM for spill, treat unknown disk as acceptable and propose 8,192 tokens as a floor. This is inappropriate for the pinned writer. The Windows probe only considers already installed, verified files. No claim about download space, disk throughput or CPU spill.
- [kv.parse_gguf_metadata and kv_cost](https://github.com/51bodila/all-uncensored-ai/blob/ea7f78802ede280b4e619f0c4d0d1e24559a9c4e/uai/kv.py#L101-L209) compute variable plus fixed cache costs. [gb_for](https://github.com/51bodila/all-uncensored-ai/blob/ea7f78802ede280b4e619f0c4d0d1e24559a9c4e/uai/kv.py#L303-L306) uses decimal GB while [NVIDIA parsing](https://github.com/51bodila/all-uncensored-ai/blob/ea7f78802ede280b4e619f0c4d0d1e24559a9c4e/uai/detect.py#L228-L252) scales MiB by 1,024. Avoid mixing them. Unknown layouts, unspecified precision or incomplete head dimensions require independent evidence before supplying coefficients. File size approximates all-resident weights, never a measured allocation.
- [models._to_model](https://github.com/51bodila/all-uncensored-ai/blob/ea7f78802ede280b4e619f0c4d0d1e24559a9c4e/uai/models.py#L444-L540) derives missing values from other fields. [Catalog](https://github.com/51bodila/all-uncensored-ai/blob/ea7f78802ede280b4e619f0c4d0d1e24559a9c4e/data/models.json) at this pin has 442 raw rows and 417 distinct gguf strings. No row has an explicit top-level license, digest or commit field. Zero exact matches for the installed GGUF repository. Do not substitute by model title. No catalog command, ranking, test prompt or download used.

### Reproduce the upstream controls

Use the Git blob IDs in the machine record. In a separate offline Python 3.11.14 lab only the named pure functions, their constants and helper definitions were evaluated from inspected files. No installer, project CLI or network lookups. Call detect.finish with os windows, ram_gb 16 and NVIDIA GPU rows with vram_gb 8. Feed ollama_vram_from_ps a fixture with size_vram in bytes. Pass the resulting object to fit.label_for(size, hw) and fit.num_ctx_for(hw["budget_gb"], size), without a Model, free_disk_gb or online lookup. These are upstream heuristic units. The design cases use explicit bytes and separate workspace assumptions, not speed benchmarks.

| Simulated input | Upstream size / budget | Upstream label / context | KadrDeck interpretation |
| --- | --- | --- | --- |
| One card, 1 used | 4 / 7 | fits / 16384 | At most 2048 for the fixed local profile |
| One card, 6 used | 4 / 2 | slow / 8192 | Limited now. CPU spill not established |
| Same, 5 in Ollama | 4 / 7 | fits / 16384 | Only 1536 MiB after the example margin. Leave the other workload alone |
| Two cards, 1 used on each | 9 / 14 | fits / 32768 | Cannot fit this resident profile on GPU 0 |
| Usage missing, no independent free reading | 4 / 7 | fits / 16384 | Unknown |

### Measured Windows input

Reused the [existing file and executable pins](../LOCAL_SCRIPT_PROPOSALS.md). SHA-256 verified GGUF, EXE and implementation DLL. Parsed the first 32 MiB of the verified file locally. Used core.gpu.query_device(0) and psutil.virtual_memory().available once. No process started for inference. Recorded measurement at 12:38:46 UTC, not a live reservation.

| Observed | Derived under stated assumptions |
| --- | --- |
| RTX 3060 Laptop, driver 621.47, 6144 MiB total, 591 used, **5404 free**. Available host RAM 14,862,684,160 bytes. | 4892 MiB after the default margin before any tighter cap. Never reconstruct free as total minus used. |
| File 4,669,552,000 bytes. GGUF qwen3, 72 layers, 8 KV heads, K/V length 128 each. Header context 262144. | FP16 estimate 72 × 8 × (128 + 128) × 2 = 294912 bytes/token. At 2048 tokens this is 576 MiB. File plus KV is 5029.23 MiB, 137.23 MiB over the example room before workspace. |
| No current lease, net manager cap, workspace measurement or live compatibility test supplied to the probe. | **UNKNOWN** for a real launch. The subtotal is a warning under a full-residency assumption. Existing successful [local runs](REUSE_TRIALS_20261210.md) remain valid. No measured OOM, throughput or quality conclusion. |

## Primary and design handoff · oss.local-fit/1

Compute on a trusted, account-scoped, current snapshot. Never accept these facts from a workflow, a catalog command or a browser. The UI can use [design.cases](LOCAL_MODEL_ADVISOR.json) **only with a visible demo label**. No live endpoint exists. Display the model reference, requested total tokens including output, effective limit, reason, alternative, observed free memory, estimated cost and unknown fields. Null means missing. Advisory can_start is always false.

- Input is a configured local registry name, [CatalogEntry](../../factory/backend/ai/roles.py), a verified profile for the exact artifact and backend, task (script, analysis, vision), total tokens and Snapshot. Vision requires independent capability evidence. Script requires text plus structured output. An opaque alias is insufficient for the caller to populate verified_artifact. Pin bytes and driver compatibility separately.
- DeviceQuery records are in ordinal order. Use only ordinal zero and its direct free reading, bounded by total minus used. ResourceClass.GPU only. Intersect free after margin with a **net** GPU cap. Intersect available RAM with its net cap. [JobSpec / Lease](../../factory/backend/jobs/queue.py) est_vram_mb is an optional floor on the estimate, not extra memory. Never subtract the same reservation twice. With a fixed runtime, shorter text alone does not shrink the allocation.
- Use only a current [worker outcome](../../factory/backend/workers/context.py). BUSY, RECOVERING and VRAM_LOW mean recheck, never implicit eviction. Unknown observations remain unknown. No page-load lease acquisition. Revalidate under the existing lock before any execution. A future adapter must bind this snapshot to the authorized job, GPU ordinal, immutable model digest, runtime build, account and timestamp, rejecting stale inputs. This probe cannot establish freshness.
- Status codes do not represent rights, quality or speed. The reason labels below are proposed localized copy. Do not turn FIT into a start button.

| Status / reason | Suggested Russian copy | Safe next action |
| --- | --- | --- |
| FIT / MEMORY_ESTIMATE_ONLY | По расчёту памяти хватает. Скорость не измерена. | Recheck when admitted |
| LIMITED / BUSY, RECOVERING, VRAM_LOW, GPU_BUDGET, RAM_BUDGET | Сейчас ресурсы заняты или свободной памяти недостаточно. | Recheck later without killing tasks |
| NO_FIT / CONTEXT_LIMIT | Запрос превышает лимит текущего профиля. | Show the verified cap. Never truncate silently |
| NO_FIT / GPU_CAPACITY, GPU_ABSENT, BACKEND_INCOMPATIBLE, ARTIFACT_MISMATCH | Этот профиль несовместим с текущими условиями. | Verify files or inspect another approved profile |
| UNKNOWN / NO_ACTIVE_BINDING, CAPABILITY_UNCONFIRMED, ARTIFACT_UNVERIFIED, BACKEND_UNVERIFIED | Совместимость модели с задачей не подтверждена. | Retain existing worker state |
| UNKNOWN / BUDGET_UNKNOWN, CONTEXT_UNKNOWN, LEASE_UNKNOWN, WEIGHTS_UNKNOWN, WORKSPACE_UNKNOWN, KV_UNKNOWN | Для оценки не хватает данных. | Name the missing inputs |
| Notes GPU0_ONLY, RESIDENT_NOT_RECLAIMED, SUBTOTAL_ABOVE_BUDGET | Учтена одна видеокарта. Память других задач не освобождается. Предварительная оценка выше бюджета. | Show only the matching clauses |

Before connecting a UI, measure peak host and device memory under the existing writer lease on a permitted run. Check exact bytes, load and release, and display uncertainty on profile or driver changes. Do not change scheduler or AI defaults.

## OpenHack · scope and local controls

[Release notes in the pinned README](https://github.com/openhackai/OpenHack/blob/2789eadd8e41e8c15444a835f25f46a30a4cefe0/README.md#L41-L56) list macOS and Linux on x64/arm64. Windows downloads are deferred. The source manifest requires Bun >=1.3.0 and [.bun-version](https://github.com/openhackai/OpenHack/blob/2789eadd8e41e8c15444a835f25f46a30a4cefe0/.bun-version) pins 1.4.5. Neither openhack nor bun was resolved on the Windows PATH checked here. No pre-approved offline installation or verified private model endpoint for this tool was established. The Daily writer is not a generic model service. No installation, active testing, code transfer, subscription or account connection.

- [Provider selection](https://github.com/openhackai/OpenHack/blob/2789eadd8e41e8c15444a835f25f46a30a4cefe0/src/providers/index.ts#L18-L37) includes OpenAI, Anthropic, Morph, Codex/Claude Code and custom Chat Completions or Responses endpoints. Local storage does not imply local processing. [Chat requests](https://github.com/openhackai/OpenHack/blob/2789eadd8e41e8c15444a835f25f46a30a4cefe0/src/providers/chat-completions.ts#L127-L173) carry messages including tool results. The [local store](https://github.com/openhackai/OpenHack/blob/2789eadd8e41e8c15444a835f25f46a30a4cefe0/src/harnesses/code-scanning/store.ts#L37-L50) can retain paths and reports.
- [Standalone telemetry](https://github.com/openhackai/OpenHack/blob/2789eadd8e41e8c15444a835f25f46a30a4cefe0/src/core/telemetry.ts#L38-L45) can send an install/update ID, version, OS and architecture when enabled. [Update checks](https://github.com/openhackai/OpenHack/blob/2789eadd8e41e8c15444a835f25f46a30a4cefe0/src/core/updates.ts) contact GitHub. Both must stay off alongside verified outbound isolation for any later internal evaluation. An endpoint label or a local dashboard is not proof of isolation.
- Reproducible substitute for this handoff is one existing **backend policy regression** suite. It tests intended behavior using synthetic accounts in process, without React, a production service or a model. From the repository root with existing Windows Python, FFmpeg and project dependencies run the commands below. The withdrawal test simulates the renderer. The workflow control covers a trusted static export tool, not MCP authorization. The standalone [#349](https://github.com/nugamak/AIContentFactory/pull/349) exercises transport, not production grants.

```powershell
$controls = (Get-Content -Raw docs/oss/LOCAL_MODEL_ADVISOR.json | ConvertFrom-Json).existing_backend_controls.tests
python -B -m pytest -p no:cacheprovider -q @controls
python -B -m pytest -p no:cacheprovider -q tools/oss-probes/test_model_advisor.py
```

Six passed. [Creative Library](../../tests/test_creative_library.py) covered upload bounds, rights, subject and revoked consent. [Review](../../tests/test_review_s21.py) covered cross-account reads and writes. [Export](../../tests/test_creative_reference_cut.py) covered wrong account, stale packet and revoked reference. [Workflow](../../tests/test_edit_workflow.py) covered exact pin, grants and provider change. These controls do not establish complete security coverage. No OpenHack observations exist. Any future report must record the source revision, policy, observation, confirming local test and the primary integrator's disposition separately. No automatic findings or production MCP claims.

## Terms

- [Upstream calculator license](https://github.com/51bodila/all-uncensored-ai/blob/ea7f78802ede280b4e619f0c4d0d1e24559a9c4e/LICENSE) is MIT. Keep the notice in any source copy. No upstream implementation, model, catalog payload or prompt is bundled. Only the measurement approach was adapted. The one installed [Qwen derivative card at the pinned revision](https://huggingface.co/DavidAU/Qwen3-8B-Hivemind-Instruct-Heretic-Abliterated-Uncensored-NEO-Imatrix-GGUF/raw/97773734e46b47752fa87dbdc222c2d6213c96c6/README.md) declares Apache-2.0. [Base card](https://huggingface.co/Qwen/Qwen3-8B) also declares Apache-2.0. This is metadata, not a completed provenance review of every merged component. No redistribution clearance for the weights, local runner or bundled libraries. The owner-installed files remain external.
- [OpenHack license](https://github.com/openhackai/OpenHack/blob/2789eadd8e41e8c15444a835f25f46a30a4cefe0/LICENSE) and [package](https://github.com/openhackai/OpenHack/blob/2789eadd8e41e8c15444a835f25f46a30a4cefe0/package.json) specify AGPL-3.0-only. [Notices](https://github.com/openhackai/OpenHack/blob/2789eadd8e41e8c15444a835f25f46a30a4cefe0/THIRD_PARTY_NOTICES.md) cover separate runtime, assets and dependency obligations. No incorporation, hosting or redistribution. Provider terms and billing are independent. Retain the tool as an external reference only.
