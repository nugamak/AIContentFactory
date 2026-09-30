import type { DiscoveryMode, JobState, OverrideScope, Platform, SourceType } from "../api/types";

export type Tone = "ok" | "warn" | "danger" | "info" | "accent" | "neutral" | "demo";

export const MODE_LABEL: Record<DiscoveryMode, string> = {
  AUTO_DISCOVERY: "Auto discovery",
  SPECIFIC_TOPIC: "Specific topic",
  TREND_WATCH: "Trend watch",
  MANUAL_SEARCH: "Manual search",
};

export const SOURCE_LABEL: Record<SourceType, string> = {
  STANDARD_VIDEO: "Standard videos",
  LONG_FORM_VIDEO: "Long videos",
  STREAM_VOD: "Completed streams",
  LIVE_STREAM: "Live streams",
  SHORT: "Shorts",
  PODCAST: "Podcasts",
  LOCAL_FILE: "Local files",
  CLOUD_MEDIA: "Cloud media",
};

export const SCOPE_LABEL: Record<OverrideScope, string> = {
  THIS_RUN_ONLY: "This run only",
  HOURS_24: "24 hours",
  DAYS_7: "7 days",
  UNTIL_DISABLED: "Until disabled",
};

export const PLATFORM_LABEL: Record<Platform, string> = {
  YOUTUBE: "YouTube",
  TIKTOK: "TikTok",
  INSTAGRAM: "Instagram",
};

export const LANGUAGE_LABEL: Record<string, string> = {
  en: "English",
  ru: "Russian",
  uz: "Uzbek",
  es: "Spanish",
  de: "German",
  fr: "French",
  pt: "Portuguese",
};

export const JOB_TONE: Record<JobState, Tone> = {
  QUEUED: "neutral",
  LEASED: "info",
  RUNNING: "accent",
  WAITING_RESOURCE: "warn",
  WAITING_APPROVAL: "warn",
  WAITING_QUOTA: "warn",
  PUBLISH_STATUS_UNKNOWN: "warn",
  RETRY_SCHEDULED: "warn",
  COMPLETED: "ok",
  FAILED: "danger",
  CANCELLED: "neutral",
  DEAD_LETTER: "danger",
};

export function stateLabel(state: string): string {
  return state.replace(/_/g, " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase());
}

export function gb(value: number, digits = 1): string {
  return value.toFixed(digits);
}

export function mbToGb(mb: number): string {
  return (mb / 1024).toFixed(1);
}

export function pct(value: number): string {
  return `${Math.round(value)}%`;
}

export function duration(seconds: number): string {
  if (seconds < 60) return `${Math.max(0, Math.round(seconds))}s`;
  const m = Math.floor(seconds / 60);
  if (m < 60) return `${m}m ${Math.round(seconds % 60)}s`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}h ${m % 60}m`;
  return `${Math.floor(h / 24)}d ${h % 24}h`;
}

export function ago(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "—";
  const seconds = (now - new Date(iso).getTime()) / 1000;
  if (seconds < 5) return "just now";
  if (seconds < 60) return `${Math.round(seconds)}s ago`;
  if (seconds < 3600) return `${Math.round(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)}h ago`;
  return `${Math.round(seconds / 86400)}d ago`;
}

export function until(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "";
  const seconds = (new Date(iso).getTime() - now) / 1000;
  if (seconds <= 0) return "expired";
  return `${duration(seconds)} left`;
}

export function dateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function shortId(id: string): string {
  return id.slice(-6).toLowerCase();
}

export function usd(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return `$${value.toFixed(2)}`;
}

export function splitWords(text: string): string[] {
  return text
    .split(/[,\n]/)
    .map((w) => w.trim())
    .filter(Boolean);
}
