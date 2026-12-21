import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";

type JobSummary = { job_id: string; stage: string; state: string };
export type ControlItem = {
  slug: string; name: string; status: string; timezone: string | null;
  workflow_id: string | null; version_id: string | number | null; workflow_sha256: string | null;
  run_id: string | null; node_id: string | null; enabled: boolean; profile_version: number | null;
  jobs: JobSummary[]; errors: JobSummary[]; next_run_at: string | null;
  daily_goal: number; slots: { time: string; slot: number; state: string | null; next: string | null }[];
  social_profiles: { platform: string; kind: "MOCK" | "DECLARED"; count: number }[];
  masters_ready: number | null; confirmed_deliveries: number | null;
  spend: number | null; currency: string | null; budget_remaining: number | null;
  permissions: { read: boolean; bulk: boolean; publish: boolean };
};
type Page = { schema: "factory.control/1"; checked_at: string; paused: boolean; items: ControlItem[]; next_after: string | null };

// Read the complete set atomically. Never mix a partial new answer with a past page.
export async function controlPages(signal: AbortSignal) {
  const items = new Map<string, ControlItem>();
  let cursor = "", checked = "", paused: boolean | undefined;
  for (;;) {
    const page: Page = await api<Page>("/api/autopilot/accounts?limit=20" +
      (cursor ? "&after=" + encodeURIComponent(cursor) : ""), "GET", undefined, {signal});
    if (page.schema !== "factory.control/1" || !Array.isArray(page.items) ||
        typeof page.paused !== "boolean" || !Number.isFinite(Date.parse(page.checked_at)) ||
        (paused != null && page.paused !== paused)) throw Error("Inconsistent control snapshot");
    checked ||= page.checked_at;
    paused = page.paused;
    for (const row of page.items) {
      if (row.permissions?.read !== true || !/^[a-z0-9][a-z0-9_-]*$/i.test(row.slug) ||
          items.has(row.slug) || ![row.jobs,row.errors,row.social_profiles,row.slots].every(Array.isArray))
        throw Error("Invalid profile summary");
      items.set(row.slug,row);
    }
    if (page.next_after === null) return { items, checked, paused };
    if (!page.next_after || page.next_after <= cursor || page.next_after !== page.items.at(-1)?.slug)
      throw Error("Invalid control cursor");
    cursor = page.next_after;
  }
}
export function useControl(enabled = true) {
  return useQuery({
    queryKey: ["factory.control/1"], enabled, queryFn: ({signal}) => controlPages(signal),
    retry: false, staleTime: 15000, refetchOnWindowFocus: false,
    refetchInterval: query => query.state.status === "error" ? false : 20000,
  });
}
