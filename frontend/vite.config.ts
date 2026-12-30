import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";

import { securityHeaders } from "./securityHeaders";

/** Adds the MSW worker to the fixture build only; "public/" would copy it to both. */
function fixtureWorker(): Plugin {
  const fileName = "mockServiceWorker.js";
  const source = readFileSync(createRequire(import.meta.url).resolve(`msw/${fileName}`), "utf8");
  return {
    name: "fixture-worker",
    configureServer(server) {
      server.middlewares.use(`/${fileName}`, (_request, response) => {
        response.setHeader("Content-Type", "text/javascript");
        response.end(source);
      });
    },
    generateBundle() {
      this.emitFile({ type: "asset", fileName, source });
    },
  };
}

// Dev identity is added here, in the local proxy, so it never reaches the browser bundle.
// The backend refuses these headers at startup in staging and public environments.
const devIdentity = {
  "X-Dev-Actor-Id": process.env.DEV_ACTOR_ID ?? "local-reviewer",
  "X-Dev-Tenant-Id": process.env.DEV_TENANT_ID ?? "tenant_alpha",
  "X-Dev-Roles": process.env.DEV_ROLES ?? "reviewer",
  "X-Dev-Patients": process.env.DEV_PATIENTS ?? "patient_syn_a1,patient_syn_a2",
};

export default defineConfig(({ mode }) => {
  const fixture = mode === "fixture";
  return {
    plugins: [react(), tailwindcss(), ...(fixture ? [fixtureWorker()] : [])],
    build: { outDir: fixture ? "dist-fixture" : "dist" },
    server: {
      port: 5173,
      strictPort: true,
      proxy: fixture ? {} : { "/v1": { target: "http://127.0.0.1:8000", headers: devIdentity } },
    },
    // Only for the built files: the development server needs inline scripts to reload a module.
    preview: { headers: securityHeaders },
    test: {
      environment: "jsdom",
      setupFiles: ["src/test/setup.ts"],
      include: ["src/**/*.test.{ts,tsx}", "scripts/**/*.test.mjs"],
      coverage: {
        include: ["src/**/*.{ts,tsx}", "scripts/**/*.mjs"],
        exclude: [
          "src/main.tsx",
          "src/fixtures/start.ts",
          "src/test/**",
          "**/*.{test,live}.*",
          "**/*.d.ts",
        ],
        thresholds: { lines: 80 },
      },
    },
  };
});
