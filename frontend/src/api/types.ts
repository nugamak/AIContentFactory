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

export type UploadObservation =
  | { outcome: "VIDEO_CONFIRMED"; video_id: string }
  | { outcome: "NO_EVIDENCE" | "INDETERMINATE" };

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
  upload_observation?: UploadObservation | null;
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

/** A provider instance from configs/ai_routing.toml; ``available`` = usable in this installation. */
export interface AIProviderInstance {
  id: string;
  label: string;
  kind: string;
  paid: boolean;
  available: boolean;
}

export interface RoleRouting {
  gateway: string;
  providers: AIProviderInstance[];
  roles: {
    role: AIRole;
    /** A model is addressed by (provider instance, opaque model ID), never by the ID alone. */
    provider: string;
    model: string;
    label: string | null;
    default_provider: string;
    default_model: string;
    overridden: boolean;
    required_capability: Capability;
    fallbacks: { provider: string; model: string }[];
  }[];
  models: { provider: string; id: string; label: string; capabilities: Capability[]; status: string; paid: boolean; priced: boolean;
    tariff?: { currency: string; input: number; output: number } }[];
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
  paid_ai: PaidAI;
  youtube: YouTubeStatus;
}

/** FA-BUDGET: paid AI is off with caps 0 until a person switches it on. Windows are days/months in time_zone. */
export interface PaidAIPolicy {
  enabled: boolean;
  daily_cap: Money;
  monthly_cap: Money;
  time_zone: string;
}

export interface PaidAI {
  policy: PaidAIPolicy;
  usage: { today: Money; this_month: Money };
  beta_caps: { daily: Money; monthly: Money };
}

/** Money (spec §125A): integer micro-units (1 unit = 1,000,000) and an ISO 4217 currency. */
export interface Money {
  /** int64 on the server; exact here up to 2^53 micros (about 9 billion units), far above any AI cost. */
  amount_micros: number;
  currency: string;
}

/** Ledger-only video roles do not take part in AI model routing. */
export type CostRole = AIRole | "DAILY_VIDEO" | "STUDIO_MUSE_MOCK" | "STUDIO_META_VIDEO";

export interface CostSummary {
  calls: number;
  /** Confirmed failures only, independently of billing. */
  failed_calls: number;
  pending_calls: number;
  unknown_outcome_calls: number;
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
    by_role: (CostSummary & { role: CostRole; model: string })[];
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

/* ---------- Discovery (spec §18A, §14A, §29A) ---------- */

export type YouTubeCredential = "FIXTURE" | "KEYRING" | "ENVIRONMENT" | "NONE" | "UNAVAILABLE";

export interface QuotaBucket {
  unit: "calls" | "units";
  factory_allowance: number;
  google_default: number;
  used: number;
  left: number;
  provider_exhausted: boolean;
}

export interface YouTubeStatus {
  credential: YouTubeCredential;
  ready: boolean;
  data_origin: "YOUTUBE_API" | "FIXTURE";
  quota: { quota_day: string; time_zone: string; facts_version: string; buckets: { SEARCH: QuotaBucket; DEFAULT: QuotaBucket } };
  allocated_active: number;
  factory_allowance: number;
  limits: {
    max_queries: number;
    max_pages_per_query: number;
    max_results_per_page: number;
    max_candidates_per_run: number;
    max_baseline_channels: number;
    baseline_uploads: number;
  };
  retention_days: number;
  facts_checked: string;
}

export type AIRankingState = "READY" | "PAID_AI_DISABLED" | "NO_PRICE" | "CAP_REACHED" | "NO_CREDENTIAL" | "NO_PROVIDER" | "CONFIG_ERROR";

export interface AIRankingStatus {
  role: AIRole;
  state: AIRankingState;
  paid_ai: PaidAIPolicy;
  provider?: string;
  model?: string;
  paid?: boolean;
}

export interface ProfileParams {
  queries: string[];
  language: string | null;
  region: string | null;
  freshness_days: number;
  duration: "any" | "short" | "medium" | "long";
  order: "relevance" | "date" | "viewCount";
  results_per_query: number;
  pages_per_query: number;
  daily_search_allocation: number;
  min_views: number;
  negative_keywords: string[];
  excluded_channel_ids: string[];
  schedule: "MANUAL" | "DAILY";
  schedule_time: string;
}

export type ProfileStatus = "ACTIVE" | "PAUSED" | "ARCHIVED";
export type RunState = "QUEUED" | "RUNNING" | "WAITING_RETRY" | "COMPLETED" | "FAILED" | "CANCELLED";

export interface Coded {
  code: string;
  params: Record<string, string | number | null>;
}

export interface DiscoveryRun {
  id: string;
  profile_id: string;
  intent: "CLIP_SOURCE";
  provider: "YOUTUBE" | "INSTAGRAM";
  trigger: "MANUAL" | "SCHEDULED";
  requested_by: string;
  profile_version: number;
  state: RunState;
  data_origin: "YOUTUBE_API" | "FIXTURE" | "LOCAL_IMPORT";
  local_pipeline_id?: string | null;
  local_topic?: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  attempts: number;
  error: { code: string; message: string } | null;
  warnings: Coded[];
  counts: Partial<Record<"search_calls" | "candidates" | "kept" | "filtered_out" | "unavailable" | "new_sources", number>>;
  ranking: { ai_state: "COMPLETED" | "PARTIAL" | "NOT_RUN" | null; ai_reason: string | null; ai_calls: number | null; version: string | null } | null;
  quota: { search_calls: number; units: number };
  queries: string[];
}

export interface DiscoveryProfile {
  id: string;
  account_id: string;
  name: string;
  intent: "CLIP_SOURCE";
  provider: "YOUTUBE";
  status: ProfileStatus;
  params: ProfileParams;
  version: number;
  created_at: string;
  updated_at: string;
  quota_today: { allocation: number; used: number; left: number };
  last_run: DiscoveryRun | null;
}

export interface DiscoveryOverview {
  account: { id: string; slug: string; name: string; niche: string; time_zone: string };
  youtube: YouTubeStatus;
  ai: AIRankingStatus;
  profiles: DiscoveryProfile[];
  runs: DiscoveryRun[];
  /** A starting plan from the account's settings; null when they cannot make a valid profile. */
  defaults: ProfileParams | null;
}

export type ScoreKind = "CHANNEL_OUTLIER" | "VELOCITY" | "NICHE_RELEVANCE" | "SHORT_POTENTIAL";
export type Level = "HIGH" | "MEDIUM" | "LOW";

/** FA-YOUTUBE Route A: a level and reasons, never the number behind them. */
export interface ScoreComponent {
  kind: ScoreKind;
  status: "OK" | "INSUFFICIENT_DATA" | "NOT_COMPUTED";
  level: Level | null;
  basis: "METRICS" | "METADATA_ONLY";
  reasons: Coded[];
  computed_at: string | null;
  expires_at: string | null;
  scorer_version: string;
}

export interface SourceView {
  id: string;
  provider: "YOUTUBE" | "INSTAGRAM";
  external_id: string;
  url: string;
  metadata_state: "AVAILABLE" | "UNAVAILABLE" | "PURGED";
  title: string | null;
  channel_title: string | null;
  channel_id: string | null;
  published_at: string | null;
  duration_seconds: number | null;
  thumbnail_url: string | null;
  live_broadcast_content: string | null;
  first_seen_at: string | null;
  fetched_at: string | null;
  refresh_due_at: string | null;
  rights: { status: "UNKNOWN" | "OWN" | "LICENSED" | "PUBLIC_DOMAIN" | "CREATIVE_COMMONS" | "PARTNER"; evidence: { license: string | null; observed_at: string | null; kind: string | null } | null };
}

export interface ResultItem {
  original?: {job_id: string; discovery_run_id: string; state: string; sha256: string;
    pipeline_id: string | null; duplicate: boolean; error_code: string | null;
    production?: {state: "PROCESSING" | "RENDER_REQUESTED" | "MANUAL" | "BLOCKED"; job_id: string | null; clip_id: string | null}};
  event: {
    status: "KEPT" | "FILTERED_OUT" | "UNAVAILABLE";
    filter_reason: string | null;
    matched_queries: string[];
    first_query_index: number;
    page: number;
    position: number;
  };
  source: SourceView;
  metrics: {
    provider: "YOUTUBE";
    observed_at: string | null;
    retain_until: string | null;
    views: number | null;
    likes: number | null;
    comments: number | null;
    channel_subscribers: number | null;
  } | null;
  components: ScoreComponent[];
}

export interface RunDetail {
  run: DiscoveryRun;
  results: { kept: ResultItem[]; filtered: ResultItem[]; unavailable: ResultItem[] };
}
