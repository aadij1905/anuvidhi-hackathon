import { defineConfig } from "@playwright/test";

// Expects the API on :8000 (make up / make dev-api). Starts the web app if it is not already running.
export default defineConfig({
  testDir: "./e2e",
  testIgnore: "**/._*", // macOS AppleDouble files on the exFAT drive
  timeout: 120_000,
  use: { baseURL: process.env.WEB_URL || "http://localhost:3000", viewport: { width: 1400, height: 900 } },
  webServer: { command: "npm run dev", url: "http://localhost:3000/simulator", reuseExistingServer: true, timeout: 120_000 },
});
