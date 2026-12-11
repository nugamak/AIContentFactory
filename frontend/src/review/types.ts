export type Framing = "FIT_BLUR" | "CENTER" | "GENERAL_SHOT";
export type ReviewState = "NEW" | "APPROVED" | "REJECTED";
export interface Range {
  first_word?: number; last_word?: number; start_us: number; end_us: number;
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
  kind?: "WHOLE_COMPOSITION";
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
export type CaptionWords = Record<string, string>;
export type Captions = { enabled: false } | { enabled: true; style: { id: string; family: string; font_sha256: string }; overrides?: CaptionWords };
export interface OpenEditOptions {
  quality: "balanced" | "high";
  preset: "highlight" | "compact";
  safe_zone: "shorts" | "reels" | "tiktok";
}
export interface Version {
  openedit?: OpenEditOptions;
  pause_cuts?: { count: number; output_duration_us: number; protect_dialogue?: true };
  captions: Captions;
  id: string; version_no: number; created_at: string; created_by: string; payload_sha256: string;
  based_on_version_id: string | null; is_current: boolean; range: Range; framing: Framing;
}
export interface HistoryVersion extends Version {
  reviews: { decision: string; reason_code: string | null; decided_at: string }[];
}
export interface EditView {
  openedit_available?: boolean;
  source?: { id: string; name: string | null };
  item_id: string; item_version: number; persisted: boolean; version: Version | null;
  based_on_version_id: string | null; range: Range; framing: Framing;
  captions: Captions; words: { index: number; text: string; start_us: number; end_us: number; output_start_us?: number }[];
  word_count: number; media_duration_us: number;
  audio_intent?: "AUDIBLE" | "INTENTIONAL_SILENCE";
  pause_cuts?: Version["pause_cuts"];
}
export interface History { item_id: string; item_version: number; versions: HistoryVersion[] }
export function captionWords(captions: Captions): CaptionWords {
  return (captions.enabled && captions.overrides) || {};
}

export function isCaptionDraft(value: unknown): value is CaptionWords {
  return !!value && typeof value === "object" && !Array.isArray(value) &&
    Object.entries(value).every(([key, text]) => /^(0|[1-9][0-9]{0,9})$/.test(key) && typeof text === "string");
}

export function sameCaptionWords(a: CaptionWords, b: CaptionWords): boolean {
  return Object.keys(a).length === Object.keys(b).length && Object.entries(a).every(([key, text]) => b[key] === text);
}

export function validCaptionWord(text: string): boolean {
  return text.length > 0 && [...text].length <= 128 && !/[\s\p{C}]/u.test(text);
}

export function isOpenEditDraft(value: unknown): value is OpenEditOptions {
  if (!value || typeof value !== "object") return false;
  const draft = value as Partial<OpenEditOptions>;
  return (draft.quality === "balanced" || draft.quality === "high") &&
    (draft.preset === "highlight" || draft.preset === "compact") &&
    (draft.safe_zone === "shorts" || draft.safe_zone === "reels" || draft.safe_zone === "tiktok");
}

export function sameOpenEdit(a: OpenEditOptions | null | undefined, b: OpenEditOptions | null | undefined): boolean {
  return !a || !b ? !a && !b : a.quality === b.quality && a.preset === b.preset && a.safe_zone === b.safe_zone;
}

export interface Draft {
  openedit?: OpenEditOptions | null;
  shortenPauses: boolean;
  protectDialogue: boolean;
  captions: boolean;
  overrides: CaptionWords;
  first: number;
  last: number;
  framing: Framing;
  expected: number;
  based: string | null;
}
export const draftOf = (edit: EditView): Draft => ({
  first: edit.range.first_word ?? 0, last: edit.range.last_word ?? 0, framing: edit.framing,
  openedit: edit.version?.openedit ?? null,
  shortenPauses: !!edit.pause_cuts, protectDialogue: !!edit.pause_cuts?.protect_dialogue,
  captions: edit.captions.enabled, overrides: captionWords(edit.captions),
  expected: edit.item_version, based: edit.based_on_version_id,
});
export function time(us: number): string {
  const ms = Math.max(0, Math.round(us / 1000));
  return `${Math.floor(ms / 60000).toString().padStart(2, "0")}:${Math.floor(ms / 1000 % 60).toString().padStart(2, "0")}.${(ms % 1000).toString().padStart(3, "0")}`;
}
export const REASONS = ["NOT_INTERESTING", "WEAK_HOOK", "BAD_START", "BAD_END", "DUPLICATE", "AUDIO_ISSUE", "VIDEO_ISSUE", "CONTENT_MISMATCH", "RIGHTS_CONCERN", "OTHER"] as const;
