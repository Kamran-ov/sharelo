// Ticket 085, `served` project: Django decides who gets the landing page.
import type { Browser, BrowserContext, Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { HOME, loginAsFixtureUser, resetFixture, ROME_TOKEN } from "./helpers";
import { Device, openOnline } from "./offline";

test.beforeEach(() => resetFixture());

const TITLE = "Share expenses without the arguing.";
const title = (page: Page) => page.getByRole("heading", { level: 1, name: TITLE });

/** Every page this context gets as HTML, and whether the landing page was ever painted. */
async function watch(context: BrowserContext) {
  const painted: string[] = [];
  const received: string[] = [];
  await context.exposeFunction("__painted", (what: string) => painted.push(what));
  await context.addInitScript(() => {
    const look = () => {
      const heading = document.querySelector("h1");
      if (heading && getComputedStyle(document.documentElement).display !== "none") (window as unknown as { __painted: (t: string) => void }).__painted(heading.textContent ?? "");
      requestAnimationFrame(look);
    };
    requestAnimationFrame(look);
  });
  context.on("response", (r) => {
    if (r.request().isNavigationRequest() && r.status() === 200) void r.text().then((t) => received.push(t), () => undefined);
  });
  return { painted, received };
}

/** What `matchMedia` says in an installed app, from before the page's first script. */
async function asInstalled(context: BrowserContext) {
  await context.addInitScript(() => {
    const real = window.matchMedia.bind(window);
    window.matchMedia = (q: string) => (q.includes("display-mode: standalone") ? ({ matches: true, media: q, addEventListener() {}, removeEventListener() {} } as unknown as MediaQueryList) : real(q));
  });
}

const phone = (browser: Browser, baseURL: string | undefined) => browser.newContext({ baseURL, viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

test("test_signed_in_and_installed_never_see_the_landing_page", async ({ browser, baseURL }) => {
  // The control: a stranger does see it, and the watch notices.
  const stranger = await phone(browser, baseURL);
  const strangers = await watch(stranger);
  const first = await stranger.newPage();
  await first.goto("/");
  await expect(title(first)).toBeVisible();
  await expect.poll(() => strangers.painted).toContain(TITLE);
  await stranger.close();

  const account = await phone(browser, baseURL);
  const page = await account.newPage();
  await loginAsFixtureUser(page);
  const seen = await watch(account);
  for (let i = 0; i < 3; i++) {
    await page.goto("/");
    await expect(page).toHaveURL(/\/groups$/);
    await expect(page.getByText("Home", { exact: true }).first()).toBeVisible();
  }
  expect(seen.painted).not.toContain(TITLE);
  expect(seen.received.filter((html) => html.includes(TITLE))).toEqual([]);
  await account.close();

  const guest = await phone(browser, baseURL);
  const joining = await guest.newPage();
  await joining.goto(`/join/${ROME_TOKEN}`);
  await joining.getByLabel(/name/i).first().fill("Gus");
  await joining.getByRole("button", { name: /join/i }).last().click();
  await expect(joining).toHaveURL(/\/g\/\d+/);
  const guests = await watch(guest);
  await joining.goto("/");
  await expect(joining).toHaveURL(/\/groups$/);
  await expect(joining.getByText("Rome trip").first()).toBeVisible();
  expect(guests.painted).not.toContain(TITLE);
  await guest.close();

  // Installed before 085, so it still opens "/", and nobody is signed in.
  const installed = await phone(browser, baseURL);
  await asInstalled(installed);
  const opened = await watch(installed);
  const app = await installed.newPage();
  await app.goto("/");
  await expect(app).toHaveURL(/\/login$/);
  await expect(app.getByRole("button", { name: "Sign in" })).toBeVisible();
  expect(opened.painted).not.toContain(TITLE);
  await installed.close();
});

test("test_the_installed_app_starts_in_the_app_and_stays_the_same_app", async ({ request }) => {
  const manifest = (await (await request.get("/manifest.webmanifest")).json()) as { id: string; start_url: string };
  expect([manifest.id, manifest.start_url]).toEqual(["/", "/groups"]);
});

test("test_the_landing_page_loads_neither_the_app_nor_its_worker", async ({ page }) => {
  const asked: string[] = [];
  page.on("request", (r) => asked.push(new URL(r.url()).pathname));
  await page.goto("/");
  await expect(title(page)).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(asked.filter((a) => /\/assets\/index|sw\.js|registerSW|\/api\//.test(a))).toEqual([]);
  expect(await page.evaluate(async () => (await navigator.serviceWorker.getRegistrations()).length)).toBe(0);
  // Every picture is there.
  const broken = await page.evaluate(async () => {
    const images = [...document.querySelectorAll("img")];
    images.forEach((i) => (i.loading = "eager"));
    await Promise.all(images.map((i) => i.decode().catch(() => undefined)));
    return images.filter((i) => i.naturalWidth === 0).map((i) => i.src);
  });
  expect(broken).toEqual([]);
});

test("test_the_links_lead_where_they_say", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Create account" }).first().click();
  await expect(page.getByRole("heading", { name: "Create account" })).toBeVisible();
  await page.goto("/");
  await page.getByRole("link", { name: "Sign in" }).first().click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await page.goto("/");
  await page.getByRole("link", { name: "Privacy" }).click();
  await expect(page).toHaveTitle("Privacy — Sharelo");
  await expect(page.getByRole("heading", { name: "The demo" })).toBeVisible();
  await page.getByRole("link", { name: "Sharelo", exact: true }).click();
  await expect(title(page)).toBeVisible();
});

test("test_a_full_server_says_so_and_the_page_stays", async ({ page }) => {
  await page.route("**/demo/api/demo/start", (route) => route.fulfill({ status: 429, json: { code: "demo_full", detail: "demo_full: Too many demos are open right now. Please try again later." } }));
  await page.goto("/");
  await page.getByRole("button", { name: "Try the demo" }).first().click();
  await expect(page.getByRole("alert").first()).toHaveText("Too many demos are open right now. Please try again later.");
  await expect(page.getByRole("button", { name: "Try the demo" }).first()).toBeEnabled();
});

test("test_offline_the_old_address_still_opens_the_app", async () => {
  const device = new Device(1);
  await device.line.up();
  try {
    const page = await device.open();
    await openOnline(page);
    await device.line.down();
    await page.goto("/");
    await expect(page.getByTestId("offline-bar")).toBeVisible();
    await expect(page.getByText("Home", { exact: true }).first()).toBeVisible();
    await page.goto(`/g/${HOME}/expenses`);
    await expect(page.getByTestId("offline-bar")).toBeVisible();
  } finally {
    await device.throwAway();
  }
});
