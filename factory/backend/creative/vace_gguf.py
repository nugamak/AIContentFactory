"""Separate GPU runtime for the pinned VACE Q4_K layout."""
import gc
from importlib.metadata import version
import time


def tensor_index(gguf, path):
    return {entry.name: entry for entry in gguf.GGUFReader(str(path)).tensors}


def materialize(entry, shape, dtype, device):
    import gguf
    import numpy as np
    import torch

    if tuple(reversed(entry.shape.tolist())) != tuple(shape):
        raise ValueError(f"GGUF shape mismatch for {entry.name}")
    result = torch.empty(tuple(shape), dtype=dtype, device=device)
    rows = result.reshape(-1, shape[-1])
    packed = entry.data.reshape(len(rows), -1)
    # Bound the temporary float32 arrays even for the wider feed-forward matrices.
    for i in range(0, len(rows), 256):
        block = gguf.quants.dequantize(packed[i:i + 256], entry.tensor_type)
        rows[i:i + len(block)].copy_(torch.from_numpy(np.array(block, copy=True)))
    return result


def encode(store, prompts, device):
    import gguf
    import numpy as np
    import torch
    from accelerate import init_empty_weights
    from diffusers.pipelines.wan.pipeline_wan_vace import prompt_clean
    from transformers import T5TokenizerFast, UMT5Config, UMT5EncoderModel

    config = UMT5Config.from_pretrained(store / "text_encoder", local_files_only=True)
    tokenizer = T5TokenizerFast.from_pretrained(store / "tokenizer", local_files_only=True)
    batch = tokenizer([prompt_clean(p) for p in prompts], padding=True, return_tensors="pt")
    if batch.input_ids.shape[1] > 512:
        raise ValueError("VACE prompt exceeds 512 tokens")
    with init_empty_weights():
        encoder = UMT5EncoderModel(config).eval().encoder
    tensors = tensor_index(gguf, store / "umt5-xxl-encoder-Q4_K_S.gguf")
    names = gguf.get_tensor_name_map(gguf.MODEL_ARCH.T5ENCODER, config.num_layers)
    params = {}
    for key, param in encoder.named_parameters():
        name = "token_embd.weight" if key == "embed_tokens.weight" else names.get_name("encoder." + key, try_suffixes=(".weight",))
        if name not in tensors or tuple(reversed(tensors[name].shape.tolist())) != tuple(param.shape):
            raise ValueError(f"Missing or mismatched UMT5 parameter {key} ({name})")
        params[key] = tensors[name]
    if set(tensors) != {entry.name for entry in params.values()}:
        raise ValueError("Unconsumed UMT5 tensors")
    unique, inverse = torch.unique(batch.input_ids, return_inverse=True)
    embed = params["embed_tokens.weight"]
    selected = gguf.quants.dequantize(embed.data[unique.numpy()], embed.tensor_type)
    inputs = torch.from_numpy(np.ascontiguousarray(selected)).to(device, torch.bfloat16)[inverse.to(device)]
    # Keep one dense encoder block on the GPU. Each pre-hook materializes exactly
    # the weights that the upstream UMT5 block will use during this forward.
    def load_block(prefix):
        def before(module, args):
            weights = {key: materialize(params[prefix + key], p.shape, torch.bfloat16, device)
                       for key, p in module.named_parameters()}
            module.load_state_dict(weights, assign=True, strict=True)
        return before

    def release(module, args, result):
        module.to_empty(device="meta")

    for i, block in enumerate(encoder.block):
        block.register_forward_pre_hook(load_block(f"block.{i}."))
        block.register_forward_hook(release)
    encoder.final_layer_norm.register_forward_pre_hook(load_block("final_layer_norm."))
    mask = batch.attention_mask.to(device)
    hidden = encoder(inputs_embeds=inputs, attention_mask=mask).last_hidden_state
    if not torch.isfinite(hidden).all():
        raise ValueError("Nonfinite text conditioning")
    padded = torch.zeros(len(prompts), 512, config.d_model, dtype=torch.bfloat16, device="cpu")
    lengths = batch.attention_mask.sum(1).tolist()
    for i, length in enumerate(lengths):
        padded[i, :length].copy_(hidden[i, :length])
    return padded, {"tensors": len(tensors), "tokens": lengths, "unique_token_rows": len(unique)}


def transformer(store):
    import gguf
    import torch
    from accelerate import init_empty_weights
    from diffusers import WanVACETransformer3DModel
    from diffusers.loaders.single_file_utils import convert_wan_transformer_to_diffusers

    tensors = convert_wan_transformer_to_diffusers(tensor_index(gguf, store / "transformer-Q4_K-comfy.gguf"))
    config = WanVACETransformer3DModel.load_config(store / "transformer", local_files_only=True)
    with init_empty_weights():
        model = WanVACETransformer3DModel.from_config(config).eval()
    state = model.state_dict()
    if state.keys() != tensors.keys():
        raise ValueError(f"Wan tensor names differ: {state.keys() ^ tensors.keys()}")
    weights = {}
    for name, param in state.items():
        dtype = torch.float32 if any(part in model._keep_in_fp32_modules for part in name.split(".")) else torch.bfloat16
        weights[name] = materialize(tensors[name], param.shape, dtype, "cpu")
    model.load_state_dict(weights, assign=True, strict=True)
    return model, len(weights)


def generate(store, image, prompt, negative_prompt, seed, size, steps, frames_count, push_in=False, *,
             first_frame=False, sequential_offload=False, pose_keyframes=None):
    import psutil
    import torch
    from diffusers import AutoencoderKLWan, UniPCMultistepScheduler, WanVACEPipeline
    from PIL import Image, ImageOps

    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
        raise ValueError("VACE_QUALIFIED_CUDA_RUNTIME_REQUIRED")
    if version("diffusers") != "0.36.0" or steps < 1:
        raise ValueError("VACE_GGUF_RUNTIME_OR_STEPS_INVALID")
    if sum((bool(push_in), bool(first_frame), pose_keyframes is not None)) > 1:
        raise ValueError("Choose one VACE video conditioning mode")
    device = torch.device("cuda")
    torch.set_num_threads(4)
    torch.cuda.reset_peak_memory_stats()
    measured = {}
    started = time.monotonic()

    def stage(name):
        torch.cuda.synchronize()
        measured[name] = round(time.monotonic() - started, 3)
        print(name, measured[name], flush=True)

    with torch.inference_mode():
        stage("start")
        embeds, encoder_info = encode(store, [prompt, negative_prompt], device)
        stage("text_encoded")
        gc.collect()
        torch.cuda.empty_cache()
        model, count = transformer(store)
        vae = AutoencoderKLWan.from_pretrained(store / "vae", torch_dtype=torch.float32, local_files_only=True)
        scheduler = UniPCMultistepScheduler.from_pretrained(store / "scheduler", local_files_only=True)
        pipe = WanVACEPipeline(tokenizer=None, text_encoder=None, vae=vae, scheduler=scheduler, transformer=model)
        if sequential_offload:
            pipe.enable_sequential_cpu_offload()
        else:
            pipe.enable_model_cpu_offload()
        vae.enable_tiling()
        pipe.set_progress_bar_config(disable=True)
        stage("models_ready")

        def step(pipeline, i, t, state):
            if i in (0, 4, 9, 14, steps - 1):
                stage(f"denoising_step_{i+1}")
            return state

        conditions = {}
        conditioning = "reference"
        if push_in:
            conditioning = "push-in-guided-frames"
            first = ImageOps.fit(image, tuple(size), method=Image.Resampling.LANCZOS)
            guides = []
            for i in range(frames_count):
                position = i / (frames_count - 1)
                inset = 0.1 * position ** 2 * (3 - 2 * position)
                x, y = size[0] * inset, size[1] * inset
                guides.append(first.resize(tuple(size), Image.Resampling.LANCZOS, box=(x, y, size[0] - x, size[1] - y)))
            conditions["video"] = guides
            conditions["mask"] = [Image.new("RGB", tuple(size), "black")] * frames_count
        elif first_frame or pose_keyframes is not None:
            if first_frame:
                conditioning = "first-frame"
                pose_keyframes = {0: ImageOps.fit(image, tuple(size), method=Image.Resampling.LANCZOS)}
            else:
                conditioning = "sparse-pose-keyframes"
            blank = Image.new("RGB", tuple(size), (127, 127, 127))
            known = Image.new("RGB", tuple(size), "black")
            unknown = Image.new("RGB", tuple(size), "white")
            conditions["video"] = [pose_keyframes.get(i, blank) for i in range(frames_count)]
            conditions["mask"] = [known if i in pose_keyframes else unknown for i in range(frames_count)]
        frames = pipe(prompt_embeds=embeds[:1].to(device), negative_prompt_embeds=embeds[1:].to(device),
                      reference_images=[image], width=size[0], height=size[1], num_frames=frames_count,
                      num_inference_steps=steps, guidance_scale=5.0, **conditions,
                      generator=torch.Generator(device="cpu").manual_seed(seed),
                      callback_on_step_end=step, output_type="pil").frames[0]
        stage("decoded")
    if len(frames) != frames_count or any(frame.size != tuple(size) for frame in frames):
        raise ValueError("VACE_FRAME_COUNT_OR_SIZE")
    mem = psutil.Process().memory_info()
    return frames, {
        "gpu": torch.cuda.get_device_name(), "gpu_peak_allocated_bytes": torch.cuda.max_memory_allocated(),
        "gpu_peak_reserved_bytes": torch.cuda.max_memory_reserved(), "windows_peak_working_set_bytes": getattr(mem, "peak_wset", None),
        "elapsed_stages_s": measured, "encoder": encoder_info, "transformer_tensors": count,
        "conditioning": conditioning,
        "offload": "sequential" if sequential_offload else "model",
        "versions": {k: version(k) for k in ("torch", "diffusers", "transformers", "gguf", "accelerate")},
    }
