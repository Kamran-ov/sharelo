import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { readFileSync } from "node:fs";

import type { Plugin } from "vite";
import { VitePWA } from "vite-plugin-pwa";
import { defineConfig } from "vitest/config";

import { lightToken } from "./src/lib/designTokens";

// Brand colours outside CSS (manifest, <meta theme-color>) are read from the one token file.
const TOKENS = readFileSync(new URL("./src/styles/tokens.css", import.meta.url), "utf8");
const THEME_COLOR = lightToken(TOKENS, "--brand-primary");
const BACKGROUND_COLOR = lightToken(TOKENS, "--surface-ground");

const themeColorMeta = (): Plugin => ({
  name: "sharelo-theme-color",
  transformIndexHtml: () => [{ tag: "meta", attrs: { name: "theme-color", content: THEME_COLOR }, injectTo: "head" }],
});

/** 085: the PWA plugin starts the service worker from every page, and it would download the whole app to somebody who only
 *  looks at the landing page. */
const noWorkerOnLanding = (): Plugin => ({
  name: "sharelo-no-worker-on-landing",
  enforce: "post",
  transformIndexHtml: {
    order: "post",
    handler: (html, { path }) => (path === "/landing.html" ? html.replace(/<script[^>]*registerSW[^>]*><\/script>/, "") : html),
  },
});

// changeOrigin stays false so Host matches the browser Origin and Django's CSRF check passes.
const apiProxy = (target: string) => ({ "/api": { target, changeOrigin: false }, "/demo/api": { target, changeOrigin: false } });

// These tests switch their time zone while they run. Only the main thread of a process can do that (assigning
// process.env.TZ), a worker thread cannot, so they run in a process of their own.
const OWN_ZONE = ["src/lib/lib.test.ts", "src/lib/trip.test.ts", "src/lib/tripSummary.test.ts"];

export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    themeColorMeta(),
    VitePWA({
      registerType: "autoUpdate",
      manifest: {
        name: "Sharelo",
        short_name: "Sharelo",
        description: "Shared expenses, simply",
        // 085: `/` is the landing page. The id stays the old address, so it is the same app for whoever has it.
        id: "/",
        start_url: "/groups",
        scope: "/",
        display: "standalone",
        theme_color: THEME_COLOR,
        background_color: BACKGROUND_COLOR,
        // 069: long-press on the installed icon (Android, desktop); iOS ignores it.
        shortcuts: [{ name: "Add expense", url: "/add", icons: [{ src: "/icons/icon-192.png", sizes: "192x192", type: "image/png" }] }],
        icons: [
          { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
          { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
          { src: "/icons/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
        ],
      },
      workbox: {
        clientsClaim: true,
        // 033: push + notificationclick handlers (public/push-sw.js); adds no caching.
        importScripts: ["push-sw.js"],
        // woff2 so offline.html renders in the brand fonts with no network.
        globPatterns: ["**/*.{js,css,html,woff2}"],
        // 085: only for people who are not signed in, and they do not have this worker.
        globIgnores: ["landing.html", "landing/**", "assets/landing-*", "**/node_modules/**"],
        skipWaiting: true,
        // ADR 030: the shell (index.html) is precached with a revision, from the same build as its scripts, and is the
        // fallback of a page load that gets no answer. Page loads stay NetworkOnly: no copy of a loaded page is ever
        // kept, or after a deploy it could point to scripts this worker does not have. Nothing under /api/ is cached
        // here; what the app keeps for reading offline is in IndexedDB and goes at sign-out.
        navigateFallback: null,
        directoryIndex: null,
        runtimeCaching: [
          {
            urlPattern: ({ request, url }) => request.mode === "navigate" && !/^\/(demo\/api|api|admin|static)(\/|$)/.test(url.pathname),
            handler: "NetworkOnly",
            options: {
              precacheFallback: { fallbackURL: "/index.html" },
              // Four seconds without an answer is no answer. Workbox offers its own timeout only with NetworkFirst, which
              // would keep a copy of each loaded page.
              plugins: [{ requestWillFetch: async ({ request }) => new Request(request, { signal: AbortSignal.timeout(4000) }) }],
            },
          },
          {
            urlPattern: ({ request }) => request.mode === "navigate",
            handler: "NetworkOnly",
            options: { precacheFallback: { fallbackURL: "/offline.html" } },
          },
        ],
      },
    }),
    noWorkerOnLanding(),
  ],
  build: { rollupOptions: { input: { index: "index.html", landing: "landing.html" } } },
  server: { proxy: apiProxy("http://localhost:8000") },
  // Playwright starts one preview per worker, each proxying to its own backend (E2E_API_PORT,
  // ticket 034); `localhost` (not 127.0.0.1) keeps Host equal to Origin.
  preview: { proxy: apiProxy(`http://localhost:${process.env.E2E_API_PORT || 8001}`) },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/setupTests.ts"],
    // Rome, as the server (FACTS): local-day tests (lib/expenseFilters) mean nothing under UTC.
    // The threads pool shares one process, so `env` alone is too late for the clock: the npm
    // scripts also start vitest with TZ=Europe/Rome (ticket 034).
    env: { TZ: "Europe/Rome" },
    projects: [
      { extends: true, test: { name: "threads", pool: "threads", exclude: ["e2e/**", "node_modules/**", ...OWN_ZONE] } },
      { extends: true, test: { name: "own-zone", pool: "forks", include: OWN_ZONE } },
    ],
    coverage: { provider: "v8", include: ["src/**"], reporter: ["text-summary", "text"] },
  },
});
