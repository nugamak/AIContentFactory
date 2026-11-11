import { defineConfig } from "@playwright/test";
import base from "./playwright.config";

export default defineConfig({
  ...base,
  testDir: "review-e2e",
  use: {
    ...base.use,
    launchOptions: {
      ...base.use?.launchOptions,
      // Chromium bypasses loopback. Other HTTP requests hit this unused local port.
      args: ["--proxy-server=http://127.0.0.1:1", "--proxy-bypass-list=localhost;127.0.0.1"],
    },
  },
});
