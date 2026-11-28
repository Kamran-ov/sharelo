import path from "node:path";

import { defineConfig } from "@playwright/test";

// `localhost`, never 127.0.0.1: the browser Origin must equal the Host Django sees through the proxy.
const BASE = "http://localhost:4173";
const SERVED = "http://localhost:8002";
export const BACKEND_ENV = {
  E2E: "1",
  SECRET_KEY: process.env.SECRET_KEY ?? "test-only-not-a-secret",
  DATABASE_URL: process.env.DATABASE_URL ?? "postgres://sharelo:sharelo@localhost:5432/sharelo_e2e",
  // What deploy/update.sh writes into .release.env on the server; Settings shows it (version.spec.ts).
  SHARELO_COMMIT: "e2e1234",
  SHARELO_DEPLOYED_AT: "2026-11-28T03:30:00Z",
  // The specs create accounts through the UI; registration.spec.ts covers the closed switch by
  // rewriting /api/me (ticket 025).
  REGISTRATION_OPEN: "true",
  // No BREVO_API_KEY: Django's file backend writes every email here; password-reset.spec.ts reads the links (ticket 028).
  E2E_MAIL_DIR: path.resolve(process.cwd(), ".e2e-mail"),
  // Ticket 033: a throwaway test-only VAPID pair so Settings shows Notifications. E2E mode never
  // sends a push (accounts/push/webpush.py), and notifications.spec.ts stubs PushManager.
  VAPID_PUBLIC_KEY: "BAQU6zZBESb8ZaUTAQAQxGHkGi3gKudz5VdZC7Eqxxd0X5ZPS99aggvi6gzhCAHpgRxlg3nzB6nfKMoy0I6Sb3w",
  VAPID_PRIVATE_KEY: "-swvxuw1nkAFCbFeI6o3bnhGb14F9xMtGW17VUBmhZs",
  VAPID_SUBJECT: "mailto:e2e@example.com",
};

export default defineConfig({
  testDir: "./e2e",
  // One database, so one worker and no parallelism.
  workers: 1,
  fullyParallel: false,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: BASE,
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    isMobile: true,
    permissions: ["clipboard-read", "clipboard-write"],
    // Optional: a Chromium that is not the one pinned @playwright/test downloads (cloud image). Unset in CI.
    launchOptions: process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {},
  },
  // `preview` goes through vite preview (4173); `served` is Django serving the built SPA itself (8002).
  projects: [
    { name: "preview", testIgnore: "pwa.spec.ts" },
    { name: "served", testMatch: "pwa.spec.ts", use: { baseURL: SERVED } },
  ],
  // Playwright owns every server: it starts them and stops them. Nobody runs them by hand.
  webServer: [
    {
      command: "python3 manage.py e2e_prepare && python3 manage.py runserver 8001 --noreload",
      cwd: "../backend",
      url: "http://localhost:8001/api/me",
      env: BACKEND_ENV,
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: "npx vite preview --port 4173 --strictPort",
      url: BASE,
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      // No e2e_prepare: the first entry already prepared the shared sharelo_e2e database.
      // frontend/dist comes from `make e2e`'s build step, shared with vite preview.
      command: "python3 manage.py runserver 8002 --noreload",
      cwd: "../backend",
      url: "http://localhost:8002/api/me",
      env: { ...BACKEND_ENV, FRONTEND_DIST: path.resolve(process.cwd(), "dist") },
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
});
