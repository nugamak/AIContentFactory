export type Framing = "FIT_BLUR" | "CENTER";
export type ReviewState = "NEW" | "APPROVED" | "REJECTED";
export interface Range {
  first_word: number; last_word: number; start_us: number; end_us: number;
  duration_us: number; time_derivation_algo: string;
}
export interface RenderStatus {
  state: "NOT_STARTED" | "UNAVAILABLE" | "QUEUED" | "RUNNING" | "RETRYING" | "FAILED" | "CANCELLED" | "READY";
  edit_version_id: string | null;
  artifact_id?: string;
  failure?: { code: string; reasons?: string[] };
}
export interface ReviewItem {
  id: string; run_id: string; rank: number; label: string; item_version: number;
  review_state: ReviewState; current_edit_version_id: string | null; reviewable: boolean;
  decision: { decision: string; reason_code: string | null; note: string | null; edit_version_id: string | null; decided_at: string } | null;
  technical_check: { state: string; reasons: string[] };
  preview: { available: boolean; artifact_id: string | null };
  rights: { class: string; blocked: boolean };
  why: { code: string; kind: "STRENGTH" | "CAUTION"; text: string }[];
  edit: { persisted: boolean; version_no: number | null; framing: Framing; range: Omit<Range, "first_word" | "last_word"> & Partial<Pick<Range, "first_word" | "last_word">> };
  approval_render: RenderStatus;
}
export interface ReviewRun {
  id: string; title: string; state: string; finished_at: string | null;
  counts: { items: number; reviewable: number; new: number; approved: number; rejected: number };
  items: ReviewItem[];
}
export type Captions = { enabled: false } | { enabled: true; style: { id: string; family: string; font_sha256: string } };
export interface Version {
  captions: Captions;
  id: string; version_no: number; created_at: string; created_by: string; payload_sha256: string;
  based_on_version_id: string | null; is_current: boolean; range: Range; framing: Framing;
}
export interface HistoryVersion extends Version {
  reviews: { decision: string; reason_code: string | null; decided_at: string }[];
}
export interface EditView {
  item_id: string; item_version: number; persisted: boolean; version: Version | null;
  based_on_version_id: string | null; range: Range; framing: Framing;
  captions: Captions; words: { index: number; text: string; start_us: number; end_us: number }[];
  word_count: number; media_duration_us: number;
}
export interface History { item_id: string; item_version: number; versions: HistoryVersion[] }
export interface Draft { captions: boolean; first: number; last: number; framing: Framing; expected: number; based: string | null }
export const draftOf = (edit: EditView): Draft => ({
  first: edit.range.first_word, last: edit.range.last_word, framing: edit.framing,
  captions: edit.captions.enabled, expected: edit.item_version, based: edit.based_on_version_id,
});
export function time(us: number): string {
  const ms = Math.max(0, Math.round(us / 1000));
  return `${Math.floor(ms / 60000).toString().padStart(2, "0")}:${Math.floor(ms / 1000 % 60).toString().padStart(2, "0")}.${(ms % 1000).toString().padStart(3, "0")}`;
}
export const REASONS = ["NOT_INTERESTING", "WEAK_HOOK", "BAD_START", "BAD_END", "DUPLICATE", "AUDIO_ISSUE", "VIDEO_ISSUE", "CONTENT_MISMATCH", "RIGHTS_CONCERN", "OTHER"] as const;
