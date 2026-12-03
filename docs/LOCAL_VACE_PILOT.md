# Local VACE pilot

An operator can explicitly request one short diagnostic shot using upstream Diffusers 0.36.0 in an existing, separate Python environment. The Factory environment has no new dependencies. This command loads no Wan2GP code. Run it only after approval of the model weights, their installation and the input rights. No download command is provided.

Use a single-character frozen production packet and a currently eligible PNG/JPEG bound to that shot as a frontal, three-quarter, profile, expression or full-body view of the character. Give explicit permission for local generative conditioning. The prompt starts with the entry's daily scenario and includes the frozen shot directions. A prompt exceeding the supported 512-token context is rejected. The receipt binds the hash of the combined prompt. Real-person likenesses, planning-only permissions, video references and restricted visual assets cannot be selected. The account review and publishing gates remain applicable to any eventual deliverable.

```text
python -m factory.backend.creative.vace_pilot --account ACCOUNT --packet production.json --shot 1 --reference SHA256 --conditioning-evidence "Permission for local conditioning with this original artwork" --seed 27 --runtime-python FULL_PATH_TO_PYTHON --model-dir EXACT_LOCAL_MODEL_DIRECTORY --out NEW_EXPORT_DIRECTORY
```

Provide an ordinary directory containing exclusively the 17 manifest files for `Wan-AI/Wan2.1-VACE-1.3B-diffusers` revision `ec4d2cb062b548996b179d493fdd05340de702a1`. File sizes, upstream LFS SHA-256s and Git blob IDs for small files are checked before loading. The store must stay unchanged throughout the run. No plugins, remote code, custom pipelines, alternate weights or Hub cache symlinks are accepted. An empty, corrupt or incomplete store gives an error before model loading.

The first engineering profile uses 17 frames at 8 fps, 20 inference steps, guidance 5, bfloat16 CUDA compute, a float32 VAE, sequential CPU offload and tiled VAE decode. The landscape, portrait and square sizes are 448×256, 256×448 and 256×256. This deliberately small 2.125-second pilot measures feasibility. It has no speech or sound. The installed Diffusers pipeline accepts the reference on the owner's GPU. Model inference, motion, resemblance, peak inference memory and speed still require a run with complete weights.

The worker uses the exact local paths, offline Hugging Face flags, isolated Python mode and rejects Python socket connections. Run within the operator's OS network isolation policy when required. A pass produces `shot/pilot.mp4` and `shot/receipt.json` together. The receipt contains model revision, source hashes, seed, dimensions, runtime, CUDA allocation and elapsed time. No master, approval, external post or publication request is created. On a failed model load or inference, inspect the stage and error type; CPU or alternative models are never retried.
