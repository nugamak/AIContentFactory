# Ranked OSS check 30. SGLang on the Windows workstation

**SOURCE_REVIEWED. DEFER.** Release `v1.0.0`, tag commit `168f85b3a1d85935da845cef2dd7fdd777329db1`, GitHub ID `740303686`. The current upstream main observed during intake was `64c4399b1bad2de25af0dab6c047cf09118896d6`. The implementation and distribution evidence below refer to the release. [Release](https://github.com/sgl-project/sglang/releases/tag/v1.0.0) · [Apache 2.0 license](https://github.com/sgl-project/sglang/blob/168f85b3a1d85935da845cef2dd7fdd777329db1/LICENSE)

## Compared with Factory

| Question | Existing Factory | SGLang evidence |
| --- | --- | --- |
| Provider contract | The Daily script worker launches pinned native llama.cpp CUDA12 AVX2, sends `/v1/chat/completions` with a JSON Schema, and validates the three scenes in Factory. | OpenAI chat serving validates the JSON-schema field. This is a plausible reuse point for the same provider contract. A runtime test must still verify fixture structure, language quality, timeouts and cancellation. [Chat implementation](https://github.com/sgl-project/sglang/blob/168f85b3a1d85935da845cef2dd7fdd777329db1/python/sglang/srt/entrypoints/openai/serving_chat.py#L1126) |
| Existing weights | The installed 4.67 GB Qwen3 8B Q4_K_M GGUF was used for the previous RU/EN three-scene evidence. [Factory worker](../../factory/backend/creative/local_script.py) · [Windows baseline](REUSE_TRIALS_20261210.md) | The release has a GGUF loader and handles an existing local file. It maps weight names through the Hugging Face model configuration and supported GGUF architecture. Compatibility and memory for Factory's exact file remain unmeasured. [Loader](https://github.com/sgl-project/sglang/blob/168f85b3a1d85935da845cef2dd7fdd777329db1/python/sglang/srt/model_loader/loader.py#L3073) |
| Native Windows distribution | Factory already has a verified `llama-server.exe`. The workstation's RTX 3060 Laptop has 6 GB VRAM. | Published SGLang and three mandatory platform packages have no compatible wheel for the current Windows Python. The pinned project declares Python >=3.11 and CUDA Python >=13.0. [Release dependencies](https://github.com/sgl-project/sglang/blob/168f85b3a1d85935da845cef2dd7fdd777329db1/python/pyproject.toml#L16) |

## Package compatibility evidence

Windows Python 3.11.14 reported `cp311-cp311-win_amd64` as its first supported tag. Comparing all of its interpreter tags with the unyanked release files returned zero compatible wheels. The checked releases offer no source distribution on PyPI. The check used package metadata. It installed no package, launched no model and made no inference claim. [Exact filenames and URLs](OSS_RANK_30_SGLANG_WINDOWS_RESULTS_20261213.json) · [Windows metadata probe](../../tools/oss-probes/sglang_windows_wheels.py)

Replay the archived filenames against your current Windows interpreter with `python tools/oss-probes/sglang_windows_wheels.py docs/oss/OSS_RANK_30_SGLANG_WINDOWS_RESULTS_20261213.json`. The replay works offline.

| Distribution | Published wheels | Compatible on this Windows interpreter |
| --- | ---: | ---: |
| [sglang 1.0.0](https://pypi.org/project/sglang/1.0.0/#files) | 6 | 0 |
| [sglang-kernel 0.4.11](https://pypi.org/project/sglang-kernel/0.4.11/#files) | 2 | 0 |
| [sgl-deep-gemm 0.2.9](https://pypi.org/project/sgl-deep-gemm/0.2.9/#files) | 2 | 0 |
| [sgl-flash-mla 1.0.5](https://pypi.org/project/sgl-flash-mla/1.0.5/#files) | 2 | 0 |

## Decision

Keep native llama.cpp for the local workflow. Reopen for a concrete Linux GPU serving requirement or a published native Windows distribution. Begin with the existing model, tokenizer and prompts if supported, then measure RU/EN validity, cold and repeated time, RAM, VRAM and resource release before ComfyUI. Any prospective host must fit the current queue and GPU lifetime contract. A separate model requires its own license and authorization. The current intake qualifies the source and package-platform boundary, with no SGLang runtime, model downloads, application integration or new dependency.

Continue at rank 31 with xyflow and the current job status and ShotPlan surfaces.
