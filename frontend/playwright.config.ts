import { defineConfig } from "@playwright/test";

const url = "http://127.0.0.1:4173";
const viewports = [
  [1440, 900],
  [1280, 800],
  [390, 844],
  [360, 800],
] as const;

// Runs on the fixture build, so "npm run build:fixture" comes first.
export default defineConfig({
  testDir: "e2e",
  forbidOnly: Boolean(process.env.CI),
  workers: 2,
  reporter: "list",
  use: { baseURL: url, browserName: "chromium", contextOptions: { reducedMotion: "reduce" } },
  projects: viewports.map(([width, height]) => ({
    name: `${String(width)}x${String(height)}`,
    use: { viewport: { width, height } },
  })),
  webServer: {
    command: "npx vite preview --mode fixture --host 127.0.0.1 --port 4173 --strictPort",
    url,
  },
});
