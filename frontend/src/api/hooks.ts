import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import type {
  AIRole,
  Account,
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
export const useJobs = (limit = 100, account?: string | null) =>
  useQuery({
    queryKey: [...keys.jobs, limit, account ?? "all"],
    queryFn: () =>
      api<{ jobs: Job[]; pipeline: string[] }>(`/api/queue/jobs?limit=${limit}${account ? `&account=${encodeURIComponent(account)}` : ""}`),
    refetchInterval: LIVE,
  });

export const useRecentErrors = () =>
  useQuery({ queryKey: keys.errors, queryFn: () => api<Job[]>("/api/queue/errors"), refetchInterval: SLOW });

export const useWorkers = () =>
  useQuery({ queryKey: keys.workers, queryFn: () => api<WorkersResponse>("/api/workers"), refetchInterval: LIVE });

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

export function useJobAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, action }: { id: string; action: "cancel" | "retry" }) =>
      api(`/api/queue/jobs/${id}/${action}`, "POST"),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: keys.jobs });
      void qc.invalidateQueries({ queryKey: keys.status });
    },
  });
}

export function useDiagnosticJob() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { stage: "noop" | "sleep" | "fail" | "gpu_hold"; seconds: number }) =>
      api<{ job_id: string }>("/api/queue/diagnostics", "POST", body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: keys.jobs }),
  });
}

export function useSetRouting() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (mode: RoutingMode) => api("/api/providers/routing", "PUT", { mode }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["providers"] }),
  });
}

export function useSetRoleModel() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ role, model }: { role: AIRole; model: string | null }) =>
      api<RoleRouting>(`/api/providers/roles/${role}`, "PUT", { model }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["providers"] }),
  });
}
