/**
 * DEMO DATA — sample clips for reviewing the Content Library and Inspector layout.
 * Nothing in this file comes from the factory. Every screen that shows it
 * labels it as demo data. Remove once the rendering pipeline produces real content.
 */
import type { DiscoveryMode, Platform } from "../api/types";

export interface DemoClip {
  id: string;
  demo: true;
  title: string;
  account: string;
  accountSlug: string;
  mode: DiscoveryMode;
  topic: string | null;
  source: string;
  status: "DRAFT" | "WAITING_REVIEW" | "APPROVED" | "PUBLISHED" | "FAILED";
  platforms: Platform[];
  branding: string;
  createdAt: string;
  publishedAt: string | null;
  views: number | null;
  errors: string[];
  durationS: number;
  hue: number;
  hook: string;
  subtitle: string[];
  clip: { sourceStart: string; sourceEnd: string; score: number };
  quality: { check: string; ok: boolean; detail: string }[];
}

const hoursAgo = (h: number) => new Date(Date.now() - h * 3600_000).toISOString();

export const DEMO_CLIPS: DemoClip[] = [
  {
    id: "demo-1",
    demo: true,
    title: "He tried the impossible jump and the whole chat lost it",
    account: "Gaming",
    accountSlug: "gaming",
    mode: "AUTO_DISCOVERY",
    topic: null,
    source: "Completed stream · 3h 12m",
    status: "WAITING_REVIEW",
    platforms: ["YOUTUBE", "TIKTOK", "INSTAGRAM"],
    branding: "Gaming default",
    createdAt: hoursAgo(2),
    publishedAt: null,
    views: null,
    errors: [],
    durationS: 34,
    hue: 248,
    hook: "Nobody thought this jump was possible…",
    subtitle: ["NOBODY", "THOUGHT", "THIS", "WAS", "POSSIBLE"],
    clip: { sourceStart: "01:42:08", sourceEnd: "01:42:42", score: 0.87 },
    quality: [
      { check: "Loudness", ok: true, detail: "-14.1 LUFS" },
      { check: "Subtitle sync", ok: true, detail: "±1 frame" },
      { check: "Safe zones", ok: true, detail: "No text under UI" },
      { check: "Rights", ok: false, detail: "UNKNOWN — needs your approval" },
    ],
  },
  {
    id: "demo-2",
    demo: true,
    title: "The first GTA 6 police chase that actually surprised me",
    account: "Gaming",
    accountSlug: "gaming",
    mode: "SPECIFIC_TOPIC",
    topic: "GTA 6",
    source: "Standard video · 18m",
    status: "PUBLISHED",
    platforms: ["YOUTUBE"],
    branding: "Gaming default",
    createdAt: hoursAgo(26),
    publishedAt: hoursAgo(20),
    views: 12840,
    errors: [],
    durationS: 41,
    hue: 200,
    hook: "Watch the helicopter at 0:03",
    subtitle: ["WATCH", "THE", "HELICOPTER"],
    clip: { sourceStart: "00:07:31", sourceEnd: "00:08:12", score: 0.81 },
    quality: [
      { check: "Loudness", ok: true, detail: "-13.8 LUFS" },
      { check: "Subtitle sync", ok: true, detail: "±1 frame" },
      { check: "Safe zones", ok: true, detail: "No text under UI" },
      { check: "Rights", ok: true, detail: "Creative Commons" },
    ],
  },
  {
    id: "demo-3",
    demo: true,
    title: "Three-ingredient flatbread in one pan",
    account: "Food",
    accountSlug: "food",
    mode: "AUTO_DISCOVERY",
    topic: null,
    source: "Long video · 27m",
    status: "APPROVED",
    platforms: ["YOUTUBE", "INSTAGRAM"],
    branding: "Food default",
    createdAt: hoursAgo(5),
    publishedAt: null,
    views: null,
    errors: [],
    durationS: 28,
    hue: 28,
    hook: "You already have all three",
    subtitle: ["YOU", "ALREADY", "HAVE", "ALL", "THREE"],
    clip: { sourceStart: "00:03:02", sourceEnd: "00:03:30", score: 0.78 },
    quality: [
      { check: "Loudness", ok: true, detail: "-14.0 LUFS" },
      { check: "Subtitle sync", ok: true, detail: "±1 frame" },
      { check: "Safe zones", ok: true, detail: "No text under UI" },
      { check: "Rights", ok: true, detail: "Licensed" },
    ],
  },
  {
    id: "demo-4",
    demo: true,
    title: "Boss fight clip — render failed on audio",
    account: "Gaming",
    accountSlug: "gaming",
    mode: "TREND_WATCH",
    topic: null,
    source: "Completed stream · 5h 40m",
    status: "FAILED",
    platforms: ["TIKTOK"],
    branding: "Gaming default",
    createdAt: hoursAgo(9),
    publishedAt: null,
    views: null,
    errors: ["render: loudnorm pass 2 failed (sample)"],
    durationS: 22,
    hue: 330,
    hook: "Phase two changes everything",
    subtitle: ["PHASE", "TWO"],
    clip: { sourceStart: "03:11:50", sourceEnd: "03:12:12", score: 0.74 },
    quality: [
      { check: "Loudness", ok: false, detail: "Not measured — render failed" },
      { check: "Subtitle sync", ok: true, detail: "±1 frame" },
      { check: "Safe zones", ok: true, detail: "No text under UI" },
      { check: "Rights", ok: false, detail: "UNKNOWN — needs your approval" },
    ],
  },
];

export const findDemoClip = (id: string) => DEMO_CLIPS.find((c) => c.id === id);
