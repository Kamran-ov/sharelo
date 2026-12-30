import os from "node:os";
import path from "node:path";

import { defineConfig, type PlaywrightTestConfig } from "@playwright/test";

import type { E2EOptions } from "./e2e/fixtures";

// Ticket 034: one backend + one vite preview + one database per worker (docs/testing.md).
// `make e2e` clones the databases with `e2e_prepare --workers $E2E_WORKERS` first; change the
// worker count through E2E_WORKERS, never `--workers`, or workers would have no servers.
export const WORKERS = Number(process.env.E2E_WORKERS || Math.max(1, Math.floor(os.cpus().length / 2)));
// `localhost`, never 127.0.0.1: the browser Origin must equal the Host Django sees through the proxy.
export const backendPort = (worker: number) => 8100 + worker;
export const previewPort = (worker: number) => 4100 + worker;
export const mailDir = (worker: number) => path.resolve(process.cwd(), ".e2e-mail", `w${worker}`);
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
  // 084: what the privacy page says about this server; the limits are the defaults.
  OPERATOR_NAME: "Ada Example",
  OPERATOR_CONTACT: "ada@example.com",
  OPERATOR_ADDRESS: "Example Street 1, 20100 Milan",
  OPERATOR_REGISTER: "MI-1234567",
  HOSTING: "Example Host, Milan",
  // No BREVO_API_KEY: Django's file backend writes every email into the worker's mailDir;
  // password-reset.spec.ts reads the links (ticket 028).
  // Ticket 033: a throwaway test-only VAPID pair so Settings shows Notifications. E2E mode never
  // sends a push (accounts/push/webpush.py), and notifications.spec.ts stubs PushManager.
  VAPID_PUBLIC_KEY: "BAQU6zZBESb8ZaUTAQAQxGHkGi3gKudz5VdZC7Eqxxd0X5ZPS99aggvi6gzhCAHpgRxlg3nzB6nfKMoy0I6Sb3w",
  VAPID_PRIVATE_KEY: "-swvxuw1nkAFCbFeI6o3bnhGb14F9xMtGW17VUBmhZs",
  VAPID_SUBJECT: "mailto:e2e@example.com",
};

export default defineConfig<E2EOptions>({
  testDir: "./e2e",
  workers: WORKERS,
  fullyParallel: true,
  retries: 0,
  reporter: [["list"]],
  use: {
    // baseURL comes from e2e/fixtures.ts: the worker's own preview (or backend, `served`).
    target: "preview",
    viewport: { width: 390, height: 844 },
    hasTouch: true,
    isMobile: true,
    permissions: ["clipboard-read", "clipboard-write"],
    // Optional: a Chromium that is not the one pinned @playwright/test downloads (cloud image).
    launchOptions: process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {},
  },
  // `isolation` runs first and alone, so its two tests are on two workers at once (KEY, 034).
  projects: [
    { name: "isolation", testMatch: "isolation.spec.ts" },
    {
      name: "phone",
      testIgnore: ["pwa.spec.ts", "security.spec.ts", "landing.spec.ts", "desktop*.spec.ts", "isolation.spec.ts"],
      dependencies: ["isolation"],
    },
    // Django serving the built SPA itself (no vite preview): the worker's backend port.
    // Only here do the pages carry the server's headers (067: security.spec.ts).
    { name: "served", testMatch: ["pwa.spec.ts", "security.spec.ts", "landing.spec.ts"], dependencies: ["isolation"], use: { target: "backend" } },
    {
      name: "desktop",
      testMatch: "desktop*.spec.ts",
      dependencies: ["isolation"],
      use: { viewport: { width: 1280, height: 800 }, isMobile: false, hasTouch: false },
    },
    // 085: makes the pictures of the landing page (`make landing-shots`), checks nothing.
    ...(process.env.LANDING_SHOTS ? [{ name: "pictures", testMatch: "landing-pictures.shots.ts" }] : []),
  ],
  // Playwright owns every server: it starts them and stops them. Nobody runs them by hand.
  webServer: Array.from({ length: WORKERS }, (_, worker): NonNullable<PlaywrightTestConfig["webServer"]> => [
    {
      command: `python3 manage.py runserver ${backendPort(worker)} --noreload`,
      cwd: "../backend",
      url: `http://localhost:${backendPort(worker)}/api/me`,
      env: {
        ...BACKEND_ENV,
        E2E_WORKER: String(worker),
        E2E_MAIL_DIR: mailDir(worker),
        // frontend/dist comes from `make e2e`'s build step, shared with vite preview.
        FRONTEND_DIST: path.resolve(process.cwd(), "dist"),
      },
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: `npx vite preview --port ${previewPort(worker)} --strictPort`,
      url: `http://localhost:${previewPort(worker)}`,
      env: { E2E_API_PORT: String(backendPort(worker)) },
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ]).flat(),
});
