import { readFileSync } from "node:fs";
import path from "node:path";

import type { Page } from "@playwright/test";

import { lightToken } from "../src/lib/designTokens";
import { expect, test } from "./fixtures";
import { HOME, loginAsFixtureUser, resetFixture, shot, worker } from "./helpers";
import { Device, openOnline } from "./offline";
import { backendPort } from "../playwright.config";

// Runs in the `served` project: the worker's Django serves the built SPA itself, no vite preview.
test.beforeEach(() => resetFixture());

const snap = (page: Page, info: import("@playwright/test").TestInfo) => shot(page, info, "015");

async function serviceWorkerControlsPage(page: Page) {
  await page.evaluate(() => navigator.serviceWorker.ready);
  // A navigation in flight while the new worker claims open pages is missed by the claim and stays
  // uncontrolled for good (reproduced in 063: 14 of 87 tries). Any load after "ready" is controlled.
  if (await page.evaluate(() => navigator.serviceWorker.controller === null)) await page.reload();
  await page.waitForFunction(() => navigator.serviceWorker.controller !== null);
}

test("test_manifest_served_with_name_and_icons", async ({ page, request }, testInfo) => {
  await page.goto("/login");
  const response = await request.get("/manifest.webmanifest");
  expect(response.status()).toBe(200);
  const manifest = await response.json();
  expect(manifest.name).toBe("Sharelo");
  expect(manifest.icons.length).toBeGreaterThanOrEqual(2);
  // 069: long-press on the installed icon opens the add form.
  expect(manifest.shortcuts).toMatchObject([{ name: "Add expense", url: "/add" }]);
  expect((await request.get(manifest.shortcuts[0].icons[0].src)).status()).toBe(200);
  for (const icon of manifest.icons) {
    const res = await request.get(icon.src);
    expect(res.status()).toBe(200);
    expect(res.headers()["content-type"]).toContain("image/png");
  }
  // Chromium downloads a .webmanifest instead of showing it, so the screenshot renders what was
  // asserted: the manifest's name and each icon, loaded from the served URLs.
  await page.evaluate((m) => {
    document.body.innerHTML = `<h1>${m.name}</h1>${m.icons
      .map((i: { src: string; sizes: string }) => `<p>${i.sizes}<br><img src="${i.src}" width="96"></p>`)
      .join("")}`;
  }, manifest);
  await expect(page.locator("img")).toHaveCount(manifest.icons.length);
  await snap(page, testInfo);
});

test("test_manifest_theme_colour_comes_from_tokens", async ({ page, request }) => {
  const tokens = readFileSync(path.resolve(process.cwd(), "src/styles/tokens.css"), "utf8");
  const manifest = await (await request.get("/manifest.webmanifest")).json();
  expect(manifest.theme_color).toBe(lightToken(tokens, "--brand-primary"));
  expect(manifest.background_color).toBe(lightToken(tokens, "--surface-ground"));
  for (const icon of manifest.icons) expect((await request.get(icon.src)).status()).toBe(200);
  await page.goto("/login");
  await expect(page.locator('meta[name="theme-color"]')).toHaveAttribute("content", lightToken(tokens, "--brand-primary"));
});

test("test_offline_page_is_styled_from_offline_css", async ({ page, request }) => {
  const res = await request.get("/offline.css");
  expect(res.status()).toBe(200);
  const tokens = readFileSync(path.resolve(process.cwd(), "src/styles/tokens.css"), "utf8");
  expect((await res.text()).startsWith(tokens)).toBe(true);
  await page.goto("/offline.html");
  await expect(page.locator('link[rel="stylesheet"][href="/offline.css"]')).toHaveCount(1);
  expect(await page.evaluate(() => getComputedStyle(document.body).backgroundColor)).toBe("rgb(244, 249, 248)");
});

test("test_service_worker_registers", async ({ page }) => {
  await page.goto("/login");
  const scope = await page.evaluate(async () => (await navigator.serviceWorker.ready).scope);
  expect(scope).toMatch(/\/$/);
});

// 073: a page load offline opens the app from the kept shell (offline.spec.ts goes on from there). Only addresses that are not
// the app's still get offline.html.
test("test_offline_reload_opens_the_app_and_admin_shows_offline_page", async ({}, testInfo) => {
  const device = new Device(2);
  await device.line.up();
  try {
    const page = await device.open();
    await openOnline(page);
    await device.line.down();
    for (const url of ["/", `/g/${HOME}/expenses`]) {
      await page.goto(url);
      await expect(page).toHaveTitle(/^sharelo$/i);
      await expect(page.getByTestId("offline-bar")).toBeVisible();
      await expect(page.getByText("Home", { exact: true }).first()).toBeVisible();
    }
    await page.goto("/add"); // the home-screen shortcut
    await expect(page.getByLabel("In one line")).toBeVisible();
    await page.goto("/admin/");
    await expect(page).toHaveTitle("Offline — Sharelo");
    await expect(page.getByText("needs a connection")).toBeVisible();
    await snap(page, testInfo);
  } finally {
    await device.throwAway();
  }
});

test("test_api_responses_are_not_kept_in_cache_storage", async ({ page }) => {
  await loginAsFixtureUser(page);
  for (const tab of ["expenses", "balances", "recurring"]) {
    await page.goto(`/g/${HOME}/${tab}`);
    await expect(page.locator("main, [data-testid], h1, h2").first()).toBeVisible();
  }
  await serviceWorkerControlsPage(page);
  const cached = await page.evaluate(async () => {
    const urls: string[] = [];
    for (const name of await caches.keys()) {
      for (const req of await (await caches.open(name)).keys()) urls.push(new URL(req.url).pathname);
    }
    return urls;
  });
  expect(cached.length).toBeGreaterThan(0);
  expect(cached.filter((u) => u.startsWith("/api/"))).toEqual([]);
  // The shell is there, the same file for everybody, and no page as it was loaded.
  expect(cached.filter((u) => u === "/index.html" || u === "/" || u.startsWith("/g/") || u === "/login")).toEqual(["/index.html"]);
  const shell = await page.evaluate(async () => (await (await caches.match("/index.html", { ignoreSearch: true }))!.text()));
  for (const mine of ["Alice", "a@example.com", "Rome trip"]) expect(shell).not.toContain(mine);
});

test("test_unknown_api_path_is_not_the_spa_shell_e2e", async ({ page, request }, testInfo) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/expenses`);
  await expect(page.getByLabel("Add expense")).toBeEnabled();
  await snap(page, testInfo);

  const unknown = await request.get("/api/does-not-exist/");
  expect(unknown.status()).toBe(404);
  expect(await unknown.text()).not.toContain('<div id="root">');

  const me = await request.get("/api/me");
  expect(me.headers()["content-type"]).toContain("application/json");
});

test("test_install_hint_visible_then_dismissed", async ({ browser }, testInfo) => {
  const context = await browser.newContext({
    baseURL: `http://localhost:${backendPort(worker())}`,
    viewport: { width: 390, height: 844 },
    userAgent:
      "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
  });
  const page = await context.newPage();
  await loginAsFixtureUser(page);
  const hint = page.getByRole("region", { name: "Install Sharelo" });
  await expect(hint).toContainText("Add to Home Screen");
  await expect(page.getByText("Home", { exact: true }).first()).toBeVisible();
  await snap(page, testInfo);
  await page.getByRole("button", { name: "Dismiss" }).click();
  await page.reload();
  await expect(page.getByText("Home", { exact: true }).first()).toBeVisible();
  await expect(hint).toHaveCount(0);
  await context.close();
});
