/**
 * DEMO DATA — sample clips for reviewing the Content Library and Inspector layout.
 * Nothing in this file comes from the factory. Every screen that shows it
 * labels it as demo data. Titles and hooks are sample *content* (English, like
 * the channels); every UI label around them comes from the i18n dictionaries.
 * Remove once the rendering pipeline produces real content.
 */
import type { DiscoveryMode, Platform, SourceType } from "../api/types";

export type QualityCheck = "loudness" | "subtitleSync" | "safeZones" | "rights";
export type QualityDetail = "frame" | "noTextUnderUi" | "rightsUnknown" | "cc" | "licensed" | "notMeasured";

export interface DemoClip {
  id: string;
  demo: true;
  title: string;
  account: string;
  accountSlug: string;
  mode: DiscoveryMode;
  topic: string | null;
  sourceType: SourceType;
  sourceDurationS: number;
  status: "DRAFT" | "WAITING_REVIEW" | "APPROVED" | "PUBLISHED" | "FAILED";
  platforms: Platform[];
  createdAt: string;
  publishedAt: string | null;
  views: number | null;
  errors: string[];
  durationS: number;
  hue: number;
  hook: string;
  subtitle: string[];
  clip: { sourceStart: string; sourceEnd: string; score: number };
  quality: { check: QualityCheck; ok: boolean; value?: string; detail?: QualityDetail }[];
}

const hoursAgo = (h: number) => new Date(Date.now() - h * 3600_000).toISOString();

const passing = (loudness: string, rights: QualityDetail): DemoClip["quality"] => [
  { check: "loudness", ok: true, value: loudness },
  { check: "subtitleSync", ok: true, detail: "frame" },
  { check: "safeZones", ok: true, detail: "noTextUnderUi" },
  { check: "rights", ok: rights !== "rightsUnknown", detail: rights },
];

export const DEMO_CLIPS: DemoClip[] = [
  {
    id: "demo-1", demo: true,
    title: "He tried the impossible jump and the whole chat lost it",
    account: "Gaming", accountSlug: "gaming", mode: "AUTO_DISCOVERY", topic: null,
    sourceType: "STREAM_VOD", sourceDurationS: 3 * 3600 + 12 * 60,
    status: "WAITING_REVIEW", platforms: ["YOUTUBE", "TIKTOK", "INSTAGRAM"],
    createdAt: hoursAgo(2), publishedAt: null, views: null, errors: [], durationS: 34, hue: 248,
    hook: "Nobody thought this jump was possible…",
    subtitle: ["NOBODY", "THOUGHT", "THIS", "WAS", "POSSIBLE"],
    clip: { sourceStart: "01:42:08", sourceEnd: "01:42:42", score: 0.87 },
    quality: passing("-14.1 LUFS", "rightsUnknown"),
  },
  {
    id: "demo-2", demo: true,
    title: "The first GTA 6 police chase that actually surprised me",
    account: "Gaming", accountSlug: "gaming", mode: "SPECIFIC_TOPIC", topic: "GTA 6",
    sourceType: "STANDARD_VIDEO", sourceDurationS: 18 * 60,
    status: "PUBLISHED", platforms: ["YOUTUBE"],
    createdAt: hoursAgo(26), publishedAt: hoursAgo(20), views: 12840, errors: [], durationS: 41, hue: 200,
    hook: "Watch the helicopter at 0:03",
    subtitle: ["WATCH", "THE", "HELICOPTER"],
    clip: { sourceStart: "00:07:31", sourceEnd: "00:08:12", score: 0.81 },
    quality: passing("-13.8 LUFS", "cc"),
  },
  {
    id: "demo-3", demo: true,
    title: "Three-ingredient flatbread in one pan",
    account: "Food", accountSlug: "food", mode: "AUTO_DISCOVERY", topic: null,
    sourceType: "LONG_FORM_VIDEO", sourceDurationS: 27 * 60,
    status: "APPROVED", platforms: ["YOUTUBE", "INSTAGRAM"],
    createdAt: hoursAgo(5), publishedAt: null, views: null, errors: [], durationS: 28, hue: 28,
    hook: "You already have all three",
    subtitle: ["YOU", "ALREADY", "HAVE", "ALL", "THREE"],
    clip: { sourceStart: "00:03:02", sourceEnd: "00:03:30", score: 0.78 },
    quality: passing("-14.0 LUFS", "licensed"),
  },
  {
    id: "demo-4", demo: true,
    title: "Boss fight clip — render failed on audio",
    account: "Gaming", accountSlug: "gaming", mode: "TREND_WATCH", topic: null,
    sourceType: "STREAM_VOD", sourceDurationS: 5 * 3600 + 40 * 60,
    status: "FAILED", platforms: ["TIKTOK"],
    createdAt: hoursAgo(9), publishedAt: null, views: null, errors: ["render: loudnorm pass 2 failed (sample)"], durationS: 22, hue: 330,
    hook: "Phase two changes everything",
    subtitle: ["PHASE", "TWO"],
    clip: { sourceStart: "03:11:50", sourceEnd: "03:12:12", score: 0.74 },
    quality: [
      { check: "loudness", ok: false, detail: "notMeasured" },
      { check: "subtitleSync", ok: true, detail: "frame" },
      { check: "safeZones", ok: true, detail: "noTextUnderUi" },
      { check: "rights", ok: false, detail: "rightsUnknown" },
    ],
  },
];

export const findDemoClip = (id: string) => DEMO_CLIPS.find((c) => c.id === id);
