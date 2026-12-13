export type Language = "ru" | "en";
export type Pair = Record<Language, string>;
export type Kind = "camera" | "light" | "style" | "recipe" | "workflow";
export interface Card {id:string; kind:Kind; name:Pair; text:Pair; version:number; provenance:string; origin_id:string; details:Record<string, unknown>}
export interface Summary {id:string; version:number; name:string; kind:"character"|"plan"}
export interface Library {cards:Card[]; groups:(Pair & {fields:(Pair & {id:string})[]})[]; origins:Record<string,string>;
  profiles:Record<string,{numeric_camera:string; model?:string; provider?:string}>; documents:Summary[]}
export interface Ref {role:string; media:string; digest:string; rights:string; evidence:string; exclusions:string; depicts_real_person?:boolean; duration_s:number|null}
export type VoiceProfile = "espeak-ru/1" | "espeak-en-us/1" | "piper-denis-ru/1" | "piper-joe-en-us/1";
export interface Person {avatar_rig?:"mira/1"|"tavi/1";avatar_voice?:VoiceProfile;name:string;person:"fictional"|"real";consent:string|null;traits:Record<string,string>;references:Ref[]}
export interface Revision<T> {id:string; version:number;sha256:string;payload:T}
export type DirectorGroup = "camera" | "frame" | "light" | "performance" | "edit" | "world";
export interface DirectorSettings { enabled?: boolean; strength: "subtle" | "standard" | "strong"; disabled: DirectorGroup[] }
export interface ShotDirection {
  continues_scene?: boolean;
  axis?: "left" | "right" | "reestablish_left" | "reestablish_right" | null;
  move_cue?: string | null;
  focal_subject?: string | null;
  light_source?: string | null;
  light_side?: "left" | "right" | "front" | "back" | null;
  animate_performance?: boolean;
  hold_after_line?: boolean;
  world_anchor?: string | null;
}
export interface StagePoint {x:number; z:number}
export type StageTarget = "primary"|"secondary"|"prop";
export interface StageLayout {primary:StagePoint; secondary?:StagePoint|null; prop:StagePoint; prop_name:string; camera:StagePoint; focus:StageTarget}
export interface SourceFrameRange {
  analysis_id:string; source_sha256:string; start_frame:number; end_frame_exclusive:number; start_us:number; end_us:number;
}
export interface Shot {stage?:StageLayout|null;scene_id?:string;sensor?:"full_frame_spherical"|null;director?:ShotDirection|null;
  reference_source?:SourceFrameRange|null;scene:string;action:string;camera:string;light:string;style:string;recipe:string;duration:number;lens_mm?:number|null;
  outfit:string;emotion:string;dialogue:string;note:string;camera_direction:string;lighting_direction:string;style_direction:string;
  start_pose:string;end_state:string;target:string;preservation:string;easing:string;spatial_position:string;bindings?:string[]|null}
export interface Pointer {id:string;version:number}
export interface Plan {director?:DirectorSettings|null;name:string;goal:string;character:Pointer;second_character:Pointer|null;workflow:string|null;
  ratio:string;resolution:string;language:Language;profile:string;music:string;captions:string;shots:Shot[]}
export interface Compiled {sha256:string;document:{plan:Plan;duration_s:number;character?:{payload:{person:string}};second_character?:unknown;
  shots:{number:number;start_s:number;end_s:number;prompt:string;camera_status:string;warnings:string[];operation?:string;references?:unknown[];
  camera_plan?:{optics?:{horizontal_fov_deg:number;vertical_fov_deg:number}}}[]}}
export type Message = (ru:string,en:string)=>string;
export function shot(scene="",action=""):Shot {
  return {scene_id:crypto.randomUUID(),scene,action,camera:"camera.dolly_in",light:"light.soft_window",style:"style.natural_documentary",recipe:"recipe.video_shot",duration:5,
    outfit:"",emotion:"",dialogue:"",note:"",camera_direction:"",lighting_direction:"",style_direction:"",start_pose:"",end_state:"",
    target:"",preservation:"",easing:"",spatial_position:""};
}
export function identifiedPlan(plan:Plan, id:string, version:number):Plan {
  return {...plan,shots:plan.shots.map((s,i)=>({...s,scene_id:s.scene_id??`legacy:${id}:${version}:${i+1}`}))};
}
export function exportFile(name:string,value:unknown) {
  const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:"application/json"}));
  const link=document.createElement("a"); link.href=url;link.download=name;link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
