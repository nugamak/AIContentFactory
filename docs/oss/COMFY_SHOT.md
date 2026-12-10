# Run a saved storyboard shot with local ComfyUI

## Generate from Daily

Provision the pinned local service and its models independently. Run the service on loopback with only the reviewed nodes and no external network, dedicate its queue and output directory to Factory, then set `FACTORY_COMFY_LOCAL_PORT` to its port and restart Factory with its GPU worker enabled. The adapter uses `127.0.0.1` and sends no credentials. Keep this port and output directory across service restarts so unresolved work can be reconciled.

Open an entry in **Daily**, expand **Edit a video from references**, then open **Generate a take** on an eligible scene. Confirm the basis for using the fictional take. The supported provider is the local five-second Wan preview. The exact scene, account, storyboard revision, provider ID and full graph digest are persisted before submission. The GPU worker checks for at least 3,072 MiB free plus Factory's configured margin. A lost acknowledgement triggers reads by the original ID. It never triggers a second submission. If no evidence appears, leave this job pending and restore the same service/output directory. A different storyboard revision is a different operation and should be created only deliberately.

While ComfyUI can still be rendering after a Factory worker exits, the GPU lock checks the service queue before admitting another job. This protection assumes the dedicated service receives no other submissions. If the service is unreachable, the pending GPU reservation is treated as uncertain. Cancelling the Factory job stops local collection, while the independent service may finish its current task. Open Queue to see the Factory job and the scene to see its ComfyUI ID and result.

The worker verifies the returned H.264 MP4, 25 frames, dimensions, duration and absence of an audio track before attaching it to the saved scene. Choose **Use this take in the edit**, select the remaining scenes, then assemble and send the full cut to Review. The regular exact-master decision remains explicit. The profile does not perform reference-conditioned generation.

## Export and run a request manually

Creative Library can export a native ComfyUI `POST /prompt` request for a frozen five-second vertical shot. Open the saved storyboard and choose **Download local ComfyUI request · 5 s** under the shot prompt. The request uses the saved goal and compiled shot directions. It includes a reproducible seed, the plan version and digest, and the stable scene ID. The available profile uses one fictional character, a direct text-only shot, no bound media and a 9:16 plan. It produces a silent 144×256 motion preview at 5 fps.

Run the request on an independently provisioned local service. A standard submission for a downloaded file named `shot.json` is:

```sh
curl -H "Content-Type: application/json" --data-binary @shot.json http://127.0.0.1:8188/prompt
```

Keep the downloaded JSON. Its filename and `prompt_id` contain the same attempt UUID. Each download gets a fresh UUID while the saved scene, plan revision and sampling seed stay the same. ComfyUI adds this UUID to the output filename through the exported SaveVideo prefix.

If the submission response is lost, look up the UUID from the download with `GET /api/jobs/{prompt_id}` or `GET /history/{prompt_id}`. Reposting the same JSON can enqueue a second execution under the same ID. When history reports success, save the output's filename, subfolder and type, then retrieve the MP4 with `GET /view`. After a service restart the tested version returned empty history and a 404 for the job. The stored output locator still returned the original bytes. If the locator is missing, inspect the operator's output directory for the attempt UUID before deciding whether to start another generation. [Server job admission](https://github.com/Comfy-Org/ComfyUI/blob/9e7bef501473f86a55fa6a2a6b8eb651e0f1ceac/server.py) · [Measured lost-response and restart trials](COMFY_SHOT_RECOVERY.json)

For a manually executed request, open **Import a take from a provider** on the exact scene in Daily, select the returned MP4 and record the provider and rights evidence. The take becomes available for that scene. Creative Library's versioned reference workflow also remains available.

On the RTX 3060 Laptop, the exact Edge download returned a five-second, 25-frame shot in 94.953 seconds after its single HTTP acknowledgement was deliberately discarded. The digest matched after stopping and restarting the server. Daily reused the same rights grant on repeat import. After restarting Factory, the three scene option lists contained the recovered take once, zero times and zero times respectively. A separate CPU experiment submitted the same UUID twice and recorded two queue numbers. [Artifact and queue receipts](COMFY_SHOT_RECOVERY.json)

## Components and machine

- ComfyUI 0.47.0 at `9e7bef501473f86a55fa6a2a6b8eb651e0f1ceac`, separate GPL-3.0 process. The service supplies prompt validation, scheduling, history, Wan conditioning, sampling, decode and MP4 output. The adapter only binds saved text, identity and seed to this graph. [HTTP server](https://github.com/Comfy-Org/ComfyUI/blob/9e7bef501473f86a55fa6a2a6b8eb651e0f1ceac/server.py) · [WanVaceToVideo](https://github.com/Comfy-Org/ComfyUI/blob/9e7bef501473f86a55fa6a2a6b8eb651e0f1ceac/comfy_extras/nodes_wan.py) · [CreateVideo and SaveVideo](https://github.com/Comfy-Org/ComfyUI/blob/9e7bef501473f86a55fa6a2a6b8eb651e0f1ceac/comfy_extras/nodes_video.py)
- `city96/ComfyUI-GGUF@6ea2651e7df66d7585f6ffee804b20e92fb38b8a` supplies the two external loaders. The repository license is Apache-2.0. The trial enabled this one custom-node directory, disabled partner nodes and used offline tokenization. [Loaders](https://github.com/city96/ComfyUI-GGUF/blob/6ea2651e7df66d7585f6ffee804b20e92fb38b8a/nodes.py) · [License](https://github.com/city96/ComfyUI-GGUF/blob/6ea2651e7df66d7585f6ffee804b20e92fb38b8a/LICENSE)
- Place `transformer-Q4_K-comfy.gguf` in the diffusion model search path and `umt5-xxl-encoder-Q4_K_S.gguf` in the text encoder search path. The earlier Factory pilot records the two exact conversions and their upstream Apache model provenance. The published transformer conversion build has not been identified. For the VAE search path use `wan_2.1_vae.safetensors` from the separate Comfy-Org snapshot, SHA-256 `2fc39d31359a4b0a64f55876d8ff7fa8d780956ae2cb13463b0223e15148976b`. The repackaged model card declares Apache-2.0. All three are operator-provisioned. The test used original text, no hosted model, conditioning photo or third-party media. [Pinned GGUF files](../../factory/backend/creative/vace_1_3b_gguf_manifest.json) · [Conversion provenance](VACE_GGUF_PREFLIGHT.json) · [VAE release](https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged/tree/d6258323e18f14c60d37899da97ca555f3118259/split_files/vae)
- The existing Factory Diffusers pilot supports a conditioned character shot with separate local workers and identity grants. Freefield adds a manifest/preset layer and model unloading. Neither was needed to submit the native fixed Comfy graph. The selected graph is a text-to-video preview. Character likeness and reference-conditioned production remain a separate qualification. [Existing VACE pilot](VACE_GGUF_RESULTS.json) · [Freefield source comparison](SPEECH_EDIT_SOURCE_REFRESH.md)

## Actual runs

| Input and route | Measured result |
|---|---|
| Factory Joe avatar clip → upstream LoadVideo / Video Slice / SaveVideo on CPU | One API job returned a 5.000 s H.264/AAC take, 360×640, 150 frames, 114,822 bytes. Its verified digest appeared as the sole choice for the second scene in a saved Factory Daily packet. |
| Original red lantern prompt → Wan/GGUF on CPU | Nine frames at 128×224, 1.500 s, 474.282 s from submission to retrieval. This established real generation independently of trimming. |
| Browser-exported frozen shot → Wan/GGUF on RTX 3060 Laptop → Daily | The exact downloaded request returned 25 H.264 frames at 144×256, 5.000 s, in 87.88 s. A new process fetched the video using the persisted ID after the submitter exited. One submission. Device-wide VRAM peaked at 2,415 MiB from 357 MiB, sampled every two seconds. |

The measured asset is visible on the table at the beginning and midpoint. Its shape and colour change in the final frame. This profile qualifies shot previews; it still needs editorial selection for production quality. In the return trial the first scene used the moving take, and the other two held a still from the same material. A new 15-second Daily cut used the three explicit choices and intentional silence. The previous storyboard revision retained its digest. [Request identity, job IDs, streams and exact artifacts](COMFY_SHOT_RESULT.json)

The first whole-composition Review job failed its existing format check. At the transition from tagged video to the untagged still, FFmpeg reinitialized the filter graph and emitted 449 frames in 15 seconds. The versioned whole-composition recipe now uses FFmpeg's constant-frame-rate output mode. Review rendered the same saved edit to 450 frames at 30 fps, 1080×1920 with stereo AAC. Edge played the exact 679,200-byte master to the end. A two-second single-source control produced identical SHA-256 digests with both recipes. Existing qualified whole masters remain available by their original producer keys. [Failed and successful worker events, media probes and control hashes](COMFY_SHOT_RESULT.json)
