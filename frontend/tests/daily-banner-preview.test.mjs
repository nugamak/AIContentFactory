import assert from "node:assert/strict";
import test from "node:test";

import {bannerPreviewAt, DAILY_BANNER_FPS, DAILY_BANNER_FRAMES} from "../src/pages/dailyBannerPreview.ts";

test("saved slide and fade uses the same absolute frame for playback and seeking", () => {
  const banner = {start_s: 4, end_s: 6, motion: "slide-fade-v1"};
  const expected = [
    [95, 0],
    [96, 0],
    [102, 0.5],
    [108, 1],
    [120, 1],
    [143, 4 / 48],
    [144, 0],
  ];
  assert.equal(DAILY_BANNER_FPS, 24);
  assert.equal(DAILY_BANNER_FRAMES, 360);
  for (const [frame, alpha] of [...expected, ...expected.toReversed()]) {
    assert.ok(Math.abs(bannerPreviewAt(banner, frame).alpha - alpha) < 1e-12, String(frame));
  }
  assert.equal(bannerPreviewAt(banner, 96).y, 1 / 8);
  assert.equal(bannerPreviewAt(banner, 120).y, 1 / 12 + 1 / 48);
});

test("still layers have exclusive endpoints and an incomplete interval stays hidden", () => {
  const banner = {start_s: 7, end_s: 9};
  assert.deepEqual(bannerPreviewAt(banner, 168), {y: 1 / 12, alpha: 1});
  assert.equal(bannerPreviewAt(banner, 215).alpha, 1);
  assert.equal(bannerPreviewAt(banner, 216).alpha, 0);
  assert.equal(bannerPreviewAt({start_s: Number.NaN, end_s: 9}, 168).alpha, 0);
});
