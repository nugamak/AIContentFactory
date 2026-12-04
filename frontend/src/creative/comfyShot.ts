import type { Compiled } from "./types";

type CompiledShot = Compiled["document"]["shots"][number];

export function supportsComfyShot({document}:Compiled, shot:CompiledShot) {
  return document.character?.payload.person === "fictional" && !document.second_character
    && document.plan.ratio === "9:16" && shot.end_s - shot.start_s === 5
    && shot.operation === "direct" && shot.references?.length === 0;
}

// ComfyUI /prompt request for the qualified stock Wan nodes and the external GGUF loaders.
export function comfyShotRequest(compiled:Compiled, shot:CompiledShot, planId:string, version:number) {
  const prompt = compiled.document.plan.goal + "\n" + shot.prompt;
  const seed = parseInt(compiled.sha256.slice(0, 8), 16) + shot.number;
  const sceneId = compiled.document.plan.shots[shot.number-1]?.scene_id ?? `legacy:${planId}:${version}:${shot.number}`;
  const promptId = crypto.randomUUID();
  return {prompt_id:promptId, extra_data: {factory_shot: {plan_id:planId, plan_version:version, plan_sha256:compiled.sha256, scene_id:sceneId}}, prompt: {
    "1": {class_type:"UnetLoaderGGUF",inputs:{unet_name:"transformer-Q4_K-comfy.gguf"}},
    "2": {class_type:"CLIPLoaderGGUF",inputs:{clip_name:"umt5-xxl-encoder-Q4_K_S.gguf",type:"wan"}},
    "3": {class_type:"VAELoader",inputs:{vae_name:"wan_2.1_vae.safetensors"}},
    "4": {class_type:"CLIPTextEncode",inputs:{clip:["2",0],text:prompt}},
    "5": {class_type:"CLIPTextEncode",inputs:{clip:["2",0],text:"text, watermark, distorted, cuts"}},
    "6": {class_type:"WanVaceToVideo",inputs:{positive:["4",0],negative:["5",0],vae:["3",0],
      width:144,height:256,length:25,batch_size:1,strength:1}},
    "7": {class_type:"ModelSamplingSD3",inputs:{model:["1",0],shift:8}},
    "8": {class_type:"KSampler",inputs:{model:["7",0],seed,steps:4,cfg:4,sampler_name:"euler",scheduler:"simple",
      positive:["6",0],negative:["6",1],latent_image:["6",2],denoise:1}},
    "9": {class_type:"VAEDecode",inputs:{samples:["8",0],vae:["3",0]}},
    "10": {class_type:"CreateVideo",inputs:{images:["9",0],fps:5}},
    "11": {class_type:"SaveVideo",inputs:{video:["10",0],format:"mp4","format.codec":"h264",
      filename_prefix:`factory/${compiled.sha256.slice(0,12)}-shot-${shot.number}-${promptId}`}},
  }};
}
