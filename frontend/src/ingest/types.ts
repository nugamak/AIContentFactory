export const rightsClasses = ["OWN", "LICENSED", "PUBLIC_DOMAIN", "CREATIVE_COMMONS", "PARTNER", "UNKNOWN"] as const;
export type RightsClass = (typeof rightsClasses)[number];

export interface CurrentRights { class: RightsClass; version: number }
export interface StagedUpload {
  upload_id: string;
  sha256: string;
  duplicate: { current_rights: CurrentRights; runs?: string[] } | null;
}
export type RunRights =
  | { class: RightsClass; basis: string | null; evidence_note: string | null }
  | { confirm_current: true; expected_rights_version: number };

export interface FinalizeBody { upload_id: string; rights: RunRights; instagram_url?: string; youtube_url?: string; youtube_topic?: string }
export interface FinalizeAttempt { key: string; body: FinalizeBody; sourceDigest?: string }
export interface StartedRun { id: string; state: string; replayed?: boolean; stem_origin?: "RECORDED" | "UNVERIFIED" }
export interface RunJob { id: string; pipeline_id: string | null; stage: string; state: string }

export function currentRights(value: unknown): CurrentRights | null {
  if (!value || typeof value !== "object") return null;
  const candidate = value as Partial<CurrentRights>;
  if (!candidate.class || !rightsClasses.includes(candidate.class) ||
      typeof candidate.version !== "number" || !Number.isInteger(candidate.version) || candidate.version < 1) return null;
  return { class: candidate.class, version: candidate.version };
}
