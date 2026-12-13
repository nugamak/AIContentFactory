import type { BannerDraft } from "./DailyPartnerBanner";

export const DAILY_BANNER_FPS = 24;
export const DAILY_BANNER_FRAMES = 15 * DAILY_BANNER_FPS;

type Timing = Pick<BannerDraft, "start_s" | "end_s" | "motion">;

export function bannerPreviewAt(banner: Timing, frame: number) {
  const first = banner.start_s * DAILY_BANNER_FPS;
  const end = banner.end_s * DAILY_BANNER_FPS;
  if (!(frame >= first && frame < end)) return {y: 1/12, alpha: 0};
  if (banner.motion !== "slide-fade-v1") return {y: 1/12, alpha: 1};

  // Match reference_cut._banner_position_and_alpha on the absolute edition frame clock.
  // Sequential play and direct seeks evaluate the same saved frame.
  const phase = (frame - first) / (end - first);
  return {y: 1/12 + (1 - phase)/24, alpha: Math.min(1, 4*phase, 4*(1 - phase))};
}
