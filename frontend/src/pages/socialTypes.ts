export interface Provider {
  platform: string;
  required_scopes: string[];
  live_gate: string;
  external_id_example: string;
  policy?: {
    mode: string;
    mock: { max_bytes: number; max_caption_chars: number; mime: string; codec: string; audio_codec:string; min_duration_us:number; max_duration_us:number|null; settings: Record<string, string[]> };
    live: { auth: string; transport: string; visibility: string; external_receipt: string; media_requirements: string; quota: string; cost: string; docs: string };
  };
  mock_quota?: { limit: number; used: number; remaining: number; resets_at: string; live_remaining: null };
}
export interface Destination {
  id: string; platform: string; label: string; external_id: string; auth_state: string; scopes: string[]; version: number;
  diagnosis?: { state: string; missing_scopes: string[]; live_verified: false };
}
export interface MasterBinding {
  item_id: string; edit_id: string; decision_id: string; artifact_id: string; sha256: string; rights_version: number;
}
export interface Master extends MasterBinding {
  label: string; duration_us: number; rights_class?: string; run_id?: string;
}
export interface Target { connection_id: string; version: number; text: string; settings?: Record<string, string> }
export interface Plan { request_id: string; master: MasterBinding; targets: Target[]; local_time: string; timezone: string }
export interface Template { id: string; version: number; name: string; platform: string; text: string; settings: Record<string, string> }
export interface Attempt {
  id: string; platform: string; connection_id: string; external_id: string; item_id: string; text: string;
  scheduled_at: string; state: string; error?: string | null; post_id: string | null; mode: "MOCK"; cost_usd: string;
  events: { kind: string; at: string; replacement_job_id?: string }[];
  master?: Pick<MasterBinding, "edit_id" | "artifact_id" | "sha256">;
  manifest_sha256?: string; settings?: Record<string,string>;
}
export interface Hub { mode: "MOCK"; timezone: string; providers: Provider[]; connections: Destination[]; masters: Master[]; jobs: Attempt[];
  socpublic_enabled?: boolean;
  templates?: Template[]; existing: {platform:string; external_id:string | null; job_id:string | null; state:string; post_id:string | null;
    post_url?:string | null; mode:"OPERATOR" | "FIXTURE"; provenance:string}[] }
export type Change = {method:"POST" | "PUT"; path:string; body:unknown; notice:string};
export type Submit = (op:Change)=>void;

export function binding(m: MasterBinding): MasterBinding {
  const { item_id, edit_id, decision_id, artifact_id, sha256, rights_version } = m;
  return { item_id, edit_id, decision_id, artifact_id, sha256, rights_version };
}

export function usable(d: Destination) {
  return d.auth_state === "MOCK_GRANTED" && (!d.diagnosis || d.diagnosis.state === "MOCK_READY");
}

export function socialPath(slug: string) { return "/api/accounts/" + encodeURIComponent(slug) + "/social"; }
