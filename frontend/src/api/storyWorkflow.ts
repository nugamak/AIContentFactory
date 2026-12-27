// Account-scoped GET /social/daily/story-workflow. Only current identifies a saved binding.
export type Pin = { id: string; version: number; sha256: string };
export type StoryOffer = {
  quote_sha256: string;
  previous_version: number;
  current: Pin | null;
  document: {
    schema: string; account_id: string; output: string; max_external_cost_usd_micros: number;
    profile_version: number; steps: string[]; topics: string[]; timezone: string; times: string[];
    plan: Pin & { name: string }; video: string; voice: string; product_sha256: string;
    banner: { start_s: number; end_s: number }; captions: boolean; writer_seed: number | null;
  };
};
