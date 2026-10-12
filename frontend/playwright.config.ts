import { defineConfig } from "@playwright/test";

// Runs against a live `factory serve` (UI built into frontend/dist) with a
// seeded database. Discovery tests also need a NET worker (`factory worker
// --kind NET`) and the server started with FACTORY_YOUTUBE_FIXTURE_FILE=
// tests/fixtures/youtube_discovery.json and FACTORY_AI_MOCK_ENABLED=true, as
// in CI. Set BASE_URL to point elsewhere; set CHROMIUM_PATH to use a
// preinstalled browser instead of `npx playwright install chromium`.
export default defineConfig({
  testDir: "e2e",
  timeout: 30_000,
  expect: { timeout: 8_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: process.env.BASE_URL ?? "http://127.0.0.1:8000",
    colorScheme: "dark",
    launchOptions: process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {},
  },
});
