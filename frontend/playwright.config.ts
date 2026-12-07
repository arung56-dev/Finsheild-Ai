import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 30_000,
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL || "http://127.0.0.1:5174",
    channel: process.env.PLAYWRIGHT_CHANNEL || "chrome",
    headless: true,
  },
});
