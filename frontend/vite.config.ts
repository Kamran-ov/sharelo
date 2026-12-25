/// <reference types="vitest" />
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { readFileSync } from "node:fs";

import { defineConfig, type Plugin } from "vite";
import { VitePWA } from "vite-plugin-pwa";

import { lightToken } from "./src/lib/designTokens";

// Brand colours outside CSS (manifest, <meta theme-color>) are read from the one token file.
const TOKENS = readFileSync(new URL("./src/styles/tokens.css", import.meta.url), "utf8");
const THEME_COLOR = lightToken(TOKENS, "--brand-primary");
const BACKGROUND_COLOR = lightToken(TOKENS, "--surface-ground");

const themeColorMeta = (): Plugin => ({
  name: "sharelo-theme-color",
  transformIndexHtml: () => [{ tag: "meta", attrs: { name: "theme-color", content: THEME_COLOR }, injectTo: "head" }],
});

// changeOrigin stays false so Host matches the browser Origin and Django's CSRF check passes.
const apiProxy = (target: string) => ({ "/api": { target, changeOrigin: false } });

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
        start_url: "/",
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
        skipWaiting: true,
        // Navigations always go to the network; offline.html (precached once, from the default
        // globPatterns) is the only fallback. The shell is never served from cache, and nothing
        // under /api/ is cached: no authenticated response may outlive logout.
        navigateFallback: null,
        globIgnores: ["**/index.html"],
        directoryIndex: null,
        runtimeCaching: [
          {
            urlPattern: ({ request }) => request.mode === "navigate",
            handler: "NetworkOnly",
            options: { precacheFallback: { fallbackURL: "/offline.html" } },
          },
        ],
      },
    }),
  ],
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
    exclude: ["e2e/**", "node_modules/**"],
    pool: "threads",
    // A worker thread cannot change its time zone by assigning process.env.TZ (only the main
    // thread of a process can), and lib.test.ts switches zones mid-test: it runs in a fork.
    poolMatchGlobs: [["**/src/lib/lib.test.ts", "forks"]],
    coverage: { provider: "v8", include: ["src/**"], reporter: ["text-summary", "text"] },
  },
});
