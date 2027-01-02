import { useIsMutating, useMutation, useQuery, useQueryClient, type QueryFilters } from "@tanstack/react-query";
import { api } from "./client";
import type {
  AIRole,
  Account,
  DiscoveryOverview,
  DiscoveryProfile,
  DiscoveryRun,
  PaidAI,
  ProfileParams,
  ProfileStatus,
  RunDetail,
  CostsResponse,
  RoleRouting,
  Connection,
  DoctorResponse,
  Job,
  LogRecord,
  OverrideScope,
  ProvidersResponse,
  RoutingMode,
  SourceType,
  SystemStatus,
  Telemetry,
  WorkersResponse,
} from "./types";

/* Live data is polled; the backend stays the only source of truth. */
const LIVE = 3000;
const SLOW = 10000;

export const keys = {
  accounts: ["accounts"] as const,
  account: (slug: string) => ["accounts", slug] as const,
  status: ["system", "status"] as const,
  telemetry: ["system", "telemetry"] as const,
  jobs: ["queue", "jobs"] as const,
  errors: ["queue", "errors"] as const,
  workers: ["workers"] as const,
  discovery: (slug: string) => ["discovery", slug] as const,
  run: (slug: string, id: string) => ["discovery", slug, "run", id] as const,
};

export const useAccounts = () =>
  useQuery({ queryKey: keys.accounts, queryFn: () => api<Account[]>("/api/accounts"), refetchInterval: SLOW });

export const useAccount = (slug: string | undefined) =>
  useQuery({
    queryKey: keys.account(slug ?? ""),
    queryFn: () => api<Account>(`/api/accounts/${slug}`),
    enabled: Boolean(slug),
  });

export const useSystemStatus = () =>
  useQuery({ queryKey: keys.status, queryFn: () => api<SystemStatus>("/api/system/status"), refetchInterval: LIVE });

export const useTelemetry = () =>
  useQuery({ queryKey: keys.telemetry, queryFn: () => api<Telemetry>("/api/system/telemetry"), refetchInterval: LIVE });

/** ``account`` is an account slug; the backend never assumes one (spec §9A). */
export const useJobs = (limit = 100, account?: string | null, jobId?: string | null) =>
  useQuery({
    queryKey: [...keys.jobs, limit, account ?? null, jobId ?? null],
    queryFn: ({signal}) => {
      const params = new URLSearchParams({limit: String(limit)});
      if (account) params.set("account", account);
      if (jobId) params.set("job_id", jobId);
      return api<{ jobs: Job[]; pipeline: string[] }>(`/api/queue/jobs?${params}`, "GET", undefined, {signal});
    },
    refetchInterval: LIVE,
  });

export const useRecentErrors = () =>
  useQuery({ queryKey: keys.errors, queryFn: () => api<Job[]>("/api/queue/errors"), refetchInterval: SLOW });

export const useWorkers = (enabled = true) =>
  useQuery({ queryKey: keys.workers, queryFn: () => api<WorkersResponse>("/api/workers"), refetchInterval: LIVE, enabled });

export const useConnections = () =>
  useQuery({ queryKey: ["connections"], queryFn: () => api<Connection[]>("/api/connections") });

export const useProviders = () =>
  useQuery({ queryKey: ["providers"], queryFn: () => api<ProvidersResponse>("/api/providers") });

export const useLogs = (level?: string) =>
  useQuery({
    queryKey: ["logs", level ?? "all"],
    queryFn: () => api<LogRecord[]>(`/api/logs?limit=300${level ? `&level=${level}` : ""}`),
    refetchInterval: 5000,
  });

export const useSettingsView = () =>
  useQuery({ queryKey: ["settings"], queryFn: () => api<Record<string, Record<string, unknown>>>("/api/system/settings") });

export const useSecurity = () =>
  useQuery({ queryKey: ["security"], queryFn: () => api<Record<string, unknown>>("/api/system/security") });

export const useDoctor = (enabled: boolean) =>
  useQuery({ queryKey: ["doctor"], queryFn: () => api<DoctorResponse>("/api/system/doctor"), enabled, staleTime: 60000 });

export const useCosts = () =>
  useQuery({ queryKey: ["costs"], queryFn: () => api<CostsResponse>("/api/costs"), refetchInterval: SLOW });

export const useContent = () =>
  useQuery({ queryKey: ["content"], queryFn: () => api<{ items: unknown[]; tracking_available: boolean }>("/api/content") });

/* ---------- mutations ---------- */

function useAccountMutation<V>(fn: (vars: V) => Promise<Account>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (account) => {
      qc.setQueryData(keys.account(account.slug), account);
      void qc.invalidateQueries({ queryKey: keys.accounts });
      void qc.invalidateQueries({ queryKey: keys.discovery(account.slug) }); // new profiles start from these settings
    },
  });
}

export interface DiscoveryChanges {
  mode?: "AUTO_DISCOVERY" | "TREND_WATCH";
  source_types?: SourceType[];
  freshness_days?: number;
  candidate_limit?: number;
  languages?: string[];
  keywords?: string[];
  negative_keywords?: string[];
  daily_target?: number;
}

export const useUpdateDiscovery = (slug: string) =>
  useAccountMutation((changes: DiscoveryChanges) => api<Account>(`/api/accounts/${slug}/discovery`, "PUT", changes));

export const useSetTopic = (slug: string) =>
  useAccountMutation(
    (body: { topic: string; scope: OverrideScope; keywords?: string[]; negative_keywords?: string[]; source_types?: SourceType[] }) =>
      api<Account>(`/api/accounts/${slug}/topic`, "POST", body),
  );

export const useManualSearch = (slug: string) =>
  useAccountMutation((instruction: string) =>
    api<Account>(`/api/accounts/${slug}/manual-search`, "POST", { instruction }),
  );

export const useDisableOverride = (slug: string) =>
  useAccountMutation((id: string) => api<Account>(`/api/accounts/${slug}/overrides/${id}`, "DELETE"));

export const useSetAccountStatus = () =>
  useAccountMutation(({ slug, status }: { slug: string; status: "ACTIVE" | "PAUSED" }) =>
    api<Account>(`/api/accounts/${slug}/status`, "POST", { status }),
  );

export function useKillSwitch() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { engaged: boolean; reason?: string; cancel_active?: boolean }) =>
      api("/api/system/kill-switch", "POST", body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: keys.status }),
  });
}

export function useJobAction(id: string) {
  const qc = useQueryClient();
  // A filter change can remount the same job while its action is still in flight.
  const mutationKey = ["queue-action", id];
  const pending = useIsMutating({ mutationKey });
  const action = useMutation({
    mutationKey,
    retry: false,
    mutationFn: (kind: "cancel" | "retry") =>
      api<{ cancelled: boolean; job: Job["state"] } | { state: Job["state"] }>(`/api/queue/jobs/${id}/${kind}`, "POST"),
    onSettled: async () => {
      // A lost response can still mean the server applied the action.
      void qc.invalidateQueries({ queryKey: keys.status });
      // Invalidation can reuse the first in-flight GET when the list has no cached data.
      // Abort snapshots from before the write, then keep the action locked through the fresh read.
      await qc.cancelQueries({ queryKey: keys.jobs });
      await qc.invalidateQueries({ queryKey: keys.jobs });
    },
  });
  return { mutateAsync: action.mutateAsync, isPending: action.isPending || pending > 0 };
}

export function useDiagnosticJob() {
  const qc = useQueryClient();
  return useMutation({
    retry: false,
    mutationFn: (body: { stage: "noop" | "sleep" | "fail" | "gpu_hold"; seconds: number }) =>
      api<{ job_id: string }>("/api/queue/diagnostics", "POST", body),
    onSettled: async () => {
      // Each POST creates a new factory job, even if its acknowledgement was lost.
      // Only unfiltered lists can contain it. Never replay the write to learn its ID.
      const lists: QueryFilters = {
        queryKey: keys.jobs,
        predicate: ({ queryKey: [, , , account, jobId] }) => account === null && jobId === null,
      };
      await qc.cancelQueries(lists);
      await qc.invalidateQueries(lists);
    },
  });
}

export function useSetRouting() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (mode: RoutingMode) => api("/api/providers/routing", "PUT", { mode }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["providers"] }),
  });
}

/** ``model: null`` resets the role to its default; ``provider`` names the provider instance. */
export function useSetRoleModel() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ role, model, provider }: { role: AIRole; model: string | null; provider?: string }) =>
      api<RoleRouting>(`/api/providers/roles/${role}`, "PUT", model === null ? { model: null } : { model, provider }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["providers"] });
      void qc.invalidateQueries({ queryKey: ["discovery"] });
    },
  });
}

/** FA-BUDGET: only a person turns paid AI on; caps are USD micros. */
export function useSetPaidAI() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { enabled: boolean; daily_cap_micros: number; monthly_cap_micros: number }) =>
      api<PaidAI>("/api/providers/paid-ai", "PUT", body),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["providers"] });
      void qc.invalidateQueries({ queryKey: ["costs"] });
      void qc.invalidateQueries({ queryKey: ["discovery"] });
    },
  });
}

/* ---------- discovery (spec §18A, §161) ---------- */

const ACTIVE_RUN = new Set(["QUEUED", "RUNNING", "WAITING_RETRY"]);
export const runIsActive = (run: Pick<DiscoveryRun, "state"> | null | undefined) => Boolean(run && ACTIVE_RUN.has(run.state));

export const useDiscovery = (slug: string) =>
  useQuery({
    queryKey: keys.discovery(slug),
    queryFn: () => api<DiscoveryOverview>(`/api/accounts/${slug}/discovery`),
    enabled: Boolean(slug),
    // Poll quickly only while a run is moving.
    refetchInterval: (q) => (q.state.data?.runs.some(runIsActive) ? 2000 : SLOW),
  });

export const useRunDetail = (slug: string, runId: string | null) =>
  useQuery({
    queryKey: keys.run(slug, runId ?? ""),
    queryFn: () => api<RunDetail>(`/api/accounts/${slug}/discovery/runs/${runId}`),
    enabled: Boolean(runId),
    refetchInterval: (q) => (runIsActive(q.state.data?.run) || q.state.data?.results.kept.some(
      item => item.original && (item.original.production?.state === "PROCESSING" ||
        !["COMPLETED","FAILED","DEAD_LETTER","CANCELLED"].includes(item.original.state))
    ) ? 2000 : false),
  });

function useDiscoveryMutation<V, R>(slug: string, fn: (vars: V) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => void qc.invalidateQueries({ queryKey: keys.discovery(slug) }),
  });
}

export const useCreateProfile = (slug: string) =>
  useDiscoveryMutation(slug, (body: { name: string; params: ProfileParams }) =>
    api<DiscoveryProfile>(`/api/accounts/${slug}/discovery/profiles`, "POST", body),
  );

export const useUpdateProfile = (slug: string) =>
  useDiscoveryMutation(
    slug,
    ({ id, ...body }: { id: string; expected_version: number; name?: string; params?: ProfileParams; status?: ProfileStatus }) =>
      api<DiscoveryProfile>(`/api/accounts/${slug}/discovery/profiles/${id}`, "PUT", body),
  );

export const useStartRun = (slug: string) =>
  useDiscoveryMutation(slug, (profileId: string) =>
    api<DiscoveryRun>(`/api/accounts/${slug}/discovery/profiles/${profileId}/runs`, "POST"),
  );

export function useCancelRun(slug: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (runId: string) => api<DiscoveryRun>(`/api/accounts/${slug}/discovery/runs/${runId}/cancel`, "POST"),
    onSuccess: (run) => {
      void qc.invalidateQueries({ queryKey: keys.discovery(slug) });
      void qc.invalidateQueries({ queryKey: keys.run(slug, run.id) });
    },
  });
}
