import type { JobState } from "../api/types";
import { useI18n } from "../i18n";

export type Tone = "ok" | "warn" | "danger" | "info" | "accent" | "neutral" | "demo";

/** Content / source languages are shown by their own names in every UI language. */
export const CONTENT_LANGUAGE: Record<string, string> = {
  en: "English",
  ru: "Русский",
  uz: "Oʻzbekcha",
  es: "Español",
  de: "Deutsch",
  fr: "Français",
  pt: "Português",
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

export function mbToGb(mb: number): string {
  return (mb / 1024).toFixed(1);
}

export function pct(value: number): string {
  return `${Math.round(value)}%`;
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

/** Locale-aware formatting for the current UI language. */
export function useFmt() {
  const { t, f, locale } = useI18n();
  const duration = (seconds: number): string => {
    if (seconds < 60) return f(t.time.s, { n: Math.max(0, Math.round(seconds)) });
    const m = Math.floor(seconds / 60);
    if (m < 60) return f(t.time.ms, { m, s: Math.round(seconds % 60) });
    const h = Math.floor(m / 60);
    if (h < 24) return f(t.time.hm, { h, m: m % 60 });
    return f(t.time.dh, { d: Math.floor(h / 24), h: h % 24 });
  };
  return {
    duration,
    ago(iso: string | null | undefined, now = Date.now()): string {
      if (!iso) return "—";
      const s = (now - new Date(iso).getTime()) / 1000;
      if (s < 5) return t.time.justNow;
      if (s < 60) return f(t.time.secondsAgo, { n: Math.round(s) });
      if (s < 3600) return f(t.time.minutesAgo, { n: Math.round(s / 60) });
      if (s < 86400) return f(t.time.hoursAgo, { n: Math.round(s / 3600) });
      return f(t.time.daysAgo, { n: Math.round(s / 86400) });
    },
    until(iso: string | null | undefined, now = Date.now()): string {
      if (!iso) return "";
      const s = (new Date(iso).getTime() - now) / 1000;
      return s <= 0 ? t.time.expired : f(t.time.left, { d: duration(s) });
    },
    dateTime(iso: string | null | undefined): string {
      if (!iso) return "—";
      return new Date(iso).toLocaleString(locale, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
    },
    time(iso: string): string {
      return new Date(iso).toLocaleTimeString(locale);
    },
    today(): string {
      return new Date().toLocaleDateString(locale, { weekday: "long", month: "long", day: "numeric" });
    },
    number(n: number): string {
      return n.toLocaleString(locale);
    },
  };
}
