/** Shapes returned by factory/backend/api/routes/*. Keep in sync with the backend. */

export type DiscoveryMode = "AUTO_DISCOVERY" | "SPECIFIC_TOPIC" | "TREND_WATCH" | "MANUAL_SEARCH";
export type SourceType =
  | "STANDARD_VIDEO"
  | "LONG_FORM_VIDEO"
  | "STREAM_VOD"
  | "LIVE_STREAM"
  | "SHORT"
  | "PODCAST"
  | "LOCAL_FILE"
  | "CLOUD_MEDIA";
export type OverrideScope = "THIS_RUN_ONLY" | "HOURS_24" | "DAYS_7" | "UNTIL_DISABLED";
export type Platform = "YOUTUBE" | "TIKTOK" | "INSTAGRAM";

export interface Discovery {
  mode: DiscoveryMode;
  base_mode: DiscoveryMode;
  optional_topic: string | null;
  keywords: string[];
  negative_keywords: string[];
  languages: string[];
  freshness_days: number;
  source_types: SourceType[];
  query_intents: string[];
  candidate_limit: number;
  ranking_profile: string;
  moment_profile: string;
  schedule: string | null;
}

export interface Override {
  id: string;
  topic: string | null;
  scope: OverrideScope;
  mode: DiscoveryMode | null;
  instruction: string | null;
  created_at: string;
  expires_at: string | null;
}

export interface Account {
  id: string;
  slug: string;
  name: string;
  status: "ACTIVE" | "PAUSED" | "ARCHIVED";
  config_version: number;
  niche: string;
  language: string;
  timezone: string;
  platforms: Platform[];
  daily_target: number;
  produced_today: number;
  approval_mode: "AUTO" | "REVIEW" | "MANUAL";
  discovery: Discovery;
  branding: {
    enabled: boolean;
    watermark_asset: string | null;
    watermark_position: string;
    watermark_opacity: number;
    font: string;
    intro_asset: string | null;
    outro_asset: string | null;
  };
  subtitles: { enabled: boolean; style: string; karaoke: boolean; max_words_per_line: number };
  publishing: { slots: string[]; catch_up_policy: string; max_catch_up_per_day: number };
  budgets: { per_job_usd: number; daily_usd: number; monthly_usd: number };
  ai: Record<string, string>;
  overrides: Override[];
  config_hash: string;
  sources: { level: string; entity_id: string; version: number }[];
}

export interface Telemetry {
  cpu: { available: boolean; percent: number; cores: number };
  ram: { available: boolean; used_gb: number; total_gb: number; percent: number };
  disk: {
    available: boolean;
    path: string;
    free_gb: number;
    total_gb: number;
    state: "OK" | "WARNING" | "CRITICAL";
    warning_gb: number;
    critical_gb: number;
  };
  gpu:
    | {
        available: true;
        name: string;
        driver: string;
        total_mb: number;
        used_mb: number;
        free_mb: number;
        utilization_pct: number | null;
      }
    | { available: false; reason: string };
}

export interface Notice {
  code: "KILL_SWITCH" | "DISK_WARNING" | "DISK_CRITICAL" | "DEAD_LETTER" | "GPU_STALE" | "SUPERVISOR_OFF";
  params: Record<string, string | number>;
  level: "danger" | "warning" | "info";
  title: string;
  detail: string;
}

export interface SystemStatus {
  version: string;
  overall: "RUNNING" | "IDLE" | "STOPPED" | "DEGRADED";
  kill_switch: { engaged: boolean; reason: string | null; cancel_active: boolean };
  supervisor_running: boolean;
  workers_live: number;
  jobs: {
    active: number;
    waiting: number;
    dead_letter: number;
    failed: number;
    completed: number;
    by_state: Record<string, number>;
  };
  notices: Notice[];
  checked_at: string;
}

export type JobState =
  | "QUEUED"
  | "LEASED"
  | "RUNNING"
  | "WAITING_RESOURCE"
  | "WAITING_APPROVAL"
  | "WAITING_QUOTA"
  | "PUBLISH_STATUS_UNKNOWN"
  | "RETRY_SCHEDULED"
  | "COMPLETED"
  | "FAILED"
  | "CANCELLED"
  | "DEAD_LETTER";

export interface Job {
  id: string;
  stage: string;
  pipeline_step: string | null;
  resource_class: string;
  state: JobState;
  priority: number;
  attempts: number;
  max_attempts: number;
  pipeline_id: string | null;
  account_id: string | null;
  lease_owner: string | null;
  error_class: string | null;
  last_error: string | null;
  result: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  finished_at: string | null;
  next_attempt_at: string;
  heartbeat_at: string | null;
}

export interface WorkerRow {
  worker_uuid: string;
  kind: string;
  pid: number;
  host: string;
  state: "IDLE" | "BUSY" | "STOPPING" | "STOPPED" | "DEAD" | "OFFLINE";
  current_job_id: string | null;
  started_at: string;
  heartbeat_at: string;
  heartbeat_age_s: number;
  runtime_s: number;
  stopped_at: string | null;
  exit_code: number | null;
}

export interface GpuLock {
  lock_name: string;
  state: "AVAILABLE" | "LOCKED" | "STALE" | "RECOVERING";
  pid: number | null;
  job_id: string | null;
  stage: string | null;
  est_vram_mb: number | null;
  acquired_at: string | null;
  heartbeat_at: string | null;
  released_at: string | null;
}

export interface WorkersResponse {
  live: WorkerRow[];
  recent: WorkerRow[];
  expected_slots: string[];
  gpu_enabled: boolean;
  gpu_locks: GpuLock[];
  gpu_lock_name: string;
}

export type ConnState = "CONNECTED" | "NOT_CONNECTED" | "AUTH_REQUIRED" | "DEGRADED" | "DISABLED";

export interface Connection {
  id: Platform;
  name: string;
  kind: "platform";
  phase: number | null;
  state: ConnState;
  used_by: string[];
}

export type RoutingMode = "CLOUD_ONLY" | "CLOUD_FIRST" | "HYBRID" | "LOCAL_FIRST" | "LOCAL_ONLY";
export type AIRole =
  | "BULK_FILTER"
  | "SECOND_FILTER"
  | "PRIMARY_ANALYSIS"
  | "FINAL_REVIEW"
  | "TIE_BREAKER"
  | "VISION_ANALYSIS"
  | "CONTENT_SAFETY";
export type Capability = "text" | "vision" | "safety";
export type CredentialSource = "KEYRING" | "ENVIRONMENT" | "NONE" | "UNAVAILABLE";

export interface RoleRouting {
  gateway: string;
  roles: {
    role: AIRole;
    model: string;
    label: string | null;
    default_model: string;
    overridden: boolean;
    required_capability: Capability;
  }[];
  models: { id: string; label: string; capabilities: Capability[] }[];
}

export interface ProvidersResponse {
  gateway: {
    id: string;
    name: string;
    kind: string;
    base_url: string;
    state: ConnState;
    credential: CredentialSource;
    detail: string;
  };
  routing_mode: { mode: RoutingMode; is_default: boolean; modes: RoutingMode[]; local_modes: RoutingMode[]; local_configured: boolean };
  roles: RoleRouting;
  direct: { id: string; name: string; state: "DISABLED"; optional: boolean }[];
  local: { id: string; name: string; state: "NOT_CONFIGURED" }[];
  credential_store: string;
  paid_calls_enabled: boolean;
}

/** Money (spec §125A): integer micro-units (1 unit = 1,000,000) and an ISO 4217 currency. */
export interface Money {
  /** int64 on the server; exact here up to 2^53 micros (about 9 billion units), far above any AI cost. */
  amount_micros: number;
  currency: string;
}

export interface CostSummary {
  calls: number;
  failed_calls: number;
  /** One total per currency; null when no call has a known cost. */
  spent: Money[] | null;
  unknown_cost_calls: number;
  input_tokens: number | null;
  output_tokens: number | null;
}

export interface CostsResponse {
  today: CostSummary & {
    day_start: string;
    time_zone: string;
    by_role: (CostSummary & { role: AIRole; model: string })[];
  };
  paid_calls_enabled: boolean;
  accounts: { slug: string; name: string; budgets: Account["budgets"] }[];
}

export interface LogRecord {
  timestamp: string | null;
  level: string;
  event: string;
  source: string;
  fields: Record<string, unknown>;
}

export interface DoctorResponse {
  checks: { group: string; name: string; status: "OK" | "WARN" | "FAIL"; detail: string }[];
  summary: { OK: number; WARN: number; FAIL: number };
}
