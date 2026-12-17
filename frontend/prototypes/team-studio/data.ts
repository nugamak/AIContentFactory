import { useEffect, useState } from "react";
import type {
  Account,
  Job,
  SystemStatus,
  Telemetry,
  ProvidersResponse,
  CostsResponse,
} from "../../src/api/types";
import type { ReviewRun, ReviewItem } from "../../src/review/types";
import type { Hub } from "../../src/pages/socialTypes";
import type { Text, Id } from "./graph";
export const live =
  location.hostname === "127.0.0.1" && location.pathname === "/ux-team" && !!document.body.dataset.lab;
export type Profile = Pick<Account, "id" | "slug" | "name" | "status" | "language" | "timezone" | "budgets">;
export const offline: Profile[] = ["Gaming", "Food"].map((name, i) => ({
  id: "offline-" + i,
  name,
  slug: name.toLowerCase(),
  status: "ACTIVE",
  timezone: "—",
  language: i ? "en" : "ru",
  budgets: { per_job_usd: 0, daily_usd: 0, monthly_usd: 0 },
}));
export type Feed = {
  costs?: CostsResponse;
  gpuReserved?: boolean;
  runs?: ReviewRun[];
  activity?: Record<string, number>;
  status?: SystemStatus;
  tel?: Telemetry;
  jobs?: Job[];
  clips?: ReviewItem[];
  providers?: ProvidersResponse;
  hub?: Hub;
  clock?: number;
  session?: {
    daily: { enabled: boolean; automatic: boolean; time: string; timezone: string } | null;
    session: { workers: string[]; paused: boolean; cycle: boolean };
  };
};
export async function get<T>(path: string, signal: AbortSignal): Promise<T | undefined> {
  if (!live) return;
  try {
    const r = await fetch("/api/" + path, { cache: "no-store", signal, redirect: "error" });
    if (!r.ok || !r.headers.get("content-type")?.includes("json")) return;
    return (await r.json()) as T;
  } catch {
    return;
  }
}
export function useFeed(a: Profile) {
  const [data, set] = useState<Feed>({}),
    [refresh, bump] = useState(0);
  useEffect(() => {
    if (!live) return;
    const ctl = new AbortController(),
      s = ctl.signal,
      slug = encodeURIComponent(a.slug),
      path = "accounts/" + slug + "/";
    let busy = false;
    async function load() {
      if (busy || document.hidden || s.aborted) return;
      busy = true;
      const [status, tel, queue, inbox, providers, hub, session, other, costs] = await Promise.all([
        get<SystemStatus>("system/status", s),
        get<Telemetry>("system/telemetry", s),
        get<{ jobs: Job[] }>("queue/jobs?limit=50&account=" + slug, s),
        get<{ runs: ReviewRun[] }>(path + "review/inbox", s),
        get<ProvidersResponse>("providers", s),
        get<Hub>(path + "social", s),
        get<Feed["session"]>(path + "social/autopilot", s),
        get<{ jobs: Job[] }>("queue/jobs?limit=100", s),
        get<CostsResponse>("costs", s),
      ]);
      busy = false;
      const activity = other ? (Object.create(null) as Record<string, number>) : undefined;
      if (activity)
        for (const j of other!.jobs)
          if (j.account_id && ["RUNNING", "LEASED"].includes(j.state))
            activity[j.account_id] = (activity[j.account_id] ?? 0) + 1;
      if (!s.aborted)
        set({
          status,
          tel,
          activity,
          costs,
          gpuReserved: other?.jobs.some(
            (j) => j.resource_class === "GPU" && ["RUNNING", "LEASED"].includes(j.state),
          ),
          runs: inbox?.runs,
          providers,
          hub,
          session,
          clock: Date.now(),
          jobs: queue?.jobs.filter((j) => j.account_id === a.id),
          clips: inbox?.runs.flatMap((r) => r.items.filter((item) => item.run_id === r.id)),
        });
    }
    void load();
    const timer = setInterval(load, 15000);
    document.addEventListener("visibilitychange", load);
    return () => {
      ctl.abort();
      clearInterval(timer);
      document.removeEventListener("visibilitychange", load);
    };
  }, [a.id, a.slug, refresh]);
  return { data, reload: () => bump((n) => n + 1) };
}
export async function halt(engaged: boolean) {
  if (!live) throw Error();
  const r = await fetch("/api/system/kill-switch", {
    method: "POST",
    redirect: "error",
    cache: "no-store",
    headers: {
      "Content-Type": "application/json",
      "X-Factory-Request": "1",
      "X-Team-Lab": document.body.dataset.lab!,
    },
    body: JSON.stringify({ engaged, cancel_active: false, reason: "team-ux-lab" }),
  });
  if (!r.ok || (await r.json()).engaged !== engaged) throw Error();
  const st = await get<SystemStatus>("system/status", new AbortController().signal);
  if (st?.kill_switch.engaged !== engaged) throw Error();
  return st;
}
export function pathFor(a: Profile, path: string) {
  const slug = encodeURIComponent(a.slug);
  if (path === "/queue") return "/queue?account=" + slug;
  return path.startsWith("/") ? path : "/a/" + slug + "/" + path;
}
export const jobUrl = (j: Pick<Job, "id">) => "/queue?job=" + encodeURIComponent(j.id);
export const clipUrl = (c: ReviewItem) => "review?" + new URLSearchParams({ run: c.run_id, clip: c.id });
export function masterUrl(a: Profile, c: ReviewItem) {
  const r = c.approval_render;
  if (
    !live ||
    c.rights.blocked ||
    !r ||
    r.state !== "READY" ||
    !r.artifact_id ||
    !r.edit_version_id ||
    r.edit_version_id !== c.current_edit_version_id
  )
    return;
  return (
    "/api/accounts/" +
    encodeURIComponent(a.slug) +
    "/content-items/" +
    encodeURIComponent(c.id) +
    "/approval-renders/" +
    encodeURIComponent(r.artifact_id)
  );
}
export function alarmJobs(f: Feed) {
  return (
    f.jobs?.filter((j) => !["CANCELLED", "COMPLETED", "RUNNING", "LEASED", "QUEUED"].includes(j.state)) ?? []
  );
}
export function summary(f: Feed, t: Text) {
  const done = f.jobs?.filter((j) => j.state === "COMPLETED").length;
  return f.jobs
    ? t("Выполнено ", "Completed ") + done + " / " + f.jobs.length
    : t("Нет данных очереди", "Queue unavailable");
}
export function statusLine(id: Id, tool: number, f: Feed, t: Text) {
  if (id === "manager")
    return f.jobs
      ? t("В работе ", "Active ") + f.jobs.filter((j) => ["RUNNING", "LEASED"].includes(j.state)).length
      : t("Нет связи с очередью", "Queue unavailable");
  if (id === "analyst") return summary(f, t);
  if (id === "publish") return t("Только черновик", "Draft only");
  if (id === "rights") return t("Проверка обязательна", "Evidence required");
  if (id === "review")
    return f.clips
      ? t("Клипов в Review ", "Review clips ") + f.clips.length
      : t("Решение человека", "Human decision");
  if (id === "video" && tool !== 2)
    return !f.session
      ? t("GPU не проверен", "GPU unknown")
      : f.session.session.paused || !f.session.session.workers.includes("GPU")
        ? t("GPU-воркер не активен", "GPU worker off")
        : t("Нужна проверка Daily", "Check in Daily");
  if ((id === "script" || id === "hook") && tool === 1)
    return t("Проверить Qwen в Daily", "Check Qwen in Daily");
  if (id === "voice" && !tool) return t("Проверить голос в Daily", "Check voice in Daily");
  return "";
}
