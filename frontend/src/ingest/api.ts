import { api } from "../api/client";
import type { ReviewRun } from "../review/types";
import type { FinalizeAttempt, RunJob, StagedUpload, StartedRun } from "./types";

const runs = (slug: string) => `/api/accounts/${encodeURIComponent(slug)}/pipeline-runs`;
const upload = (slug: string, id: string) => `${runs(slug)}/uploads/${encodeURIComponent(id)}`;

export function checkOriginal(slug: string, id: string, signal: AbortSignal) {
  return api<{ linked: boolean; original_run_id: string | null }>(
    runs(slug) + "/youtube-originals/" + encodeURIComponent(id), "GET", undefined, { signal });
}

export function reserveUpload(slug: string, file: File, signal: AbortSignal) {
  return api<{ upload_id: string }>(`${runs(slug)}/uploads`, "POST", { name: file.name, size: file.size }, { signal });
}

export function stageUpload(slug: string, id: string, file: File, signal: AbortSignal) {
  return api<StagedUpload>(upload(slug, id), "PUT", undefined, { raw: file, signal });
}

export function discardUpload(slug: string, id: string, signal: AbortSignal) {
  return api(upload(slug, id), "DELETE", undefined, { signal });
}

export function finalizeUpload(slug: string, attempt: FinalizeAttempt, signal: AbortSignal) {
  return api<StartedRun>(runs(slug), "POST", attempt.body, { idempotencyKey: attempt.key, signal });
}

export function readRunReview(slug: string, id: string, signal: AbortSignal) {
  return api<ReviewRun>(`${runs(slug)}/${encodeURIComponent(id)}/review`, "GET", undefined, { signal });
}

export async function readRunJobs(slug: string, id: string, signal: AbortSignal) {
  const { jobs } = await api<{ jobs: RunJob[] }>(`/api/queue/jobs?account=${encodeURIComponent(slug)}&limit=100`, "GET", undefined, { signal });
  return jobs.filter(job => job.pipeline_id === id && job.stage.startsWith("s1."));
}
