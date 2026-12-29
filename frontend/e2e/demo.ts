// Ticket 085 in the browser, shared by the phone and desktop specs.
import path from "node:path";

import type { Browser, BrowserContext, Page } from "@playwright/test";

import { backendPort } from "../playwright.config";
import { expect } from "./fixtures";
import { worker } from "./helpers";

export type Layout = "phone" | "desktop";

/** Django itself: only there are the landing page and the headers of the real server. */
export const served = (address = "/") => `http://localhost:${backendPort(worker())}${address}`;

export const bar = (page: Page) => page.getByTestId("demo-bar");

/** From the landing page, as a visitor does it. */
export async function startDemo(page: Page): Promise<string> {
  await page.goto(served("/"));
  await page.getByRole("button", { name: "Try the demo" }).first().click();
  await expect(page).toHaveURL(/\/demo\/g\/\d+\/expenses$/, { timeout: 60_000 });
  await expect(bar(page)).toContainText("Demo · Invented data, deleted");
  return page.url().replace(/\/expenses$/, "");
}

const line = (page: Page) => page.getByLabel("In one line");

/** One expense in one line, through the form of the layout. */
export async function add(page: Page, layout: Layout, text: string): Promise<void> {
  if (layout === "phone") await page.getByLabel("Add expense").click();
  else await page.getByRole("button", { name: /Add expense/ }).first().click();
  await line(page).fill(text);
  await line(page).press("Tab");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(line(page)).toHaveCount(0);
}

export async function checkDemoFromTheLandingPage(page: Page, layout: Layout): Promise<void> {
  const home = await startDemo(page);
  await add(page, layout, "50 garden chairs");
  await expect(page.getByText("garden chairs").first()).toBeVisible();
  await page.goto(`${home}/balances`);
  await expect(page.getByText(/owes? /).first()).toBeVisible();
  await page.reload();
  await expect(bar(page)).toBeVisible();
  await page.goto(`${home}/expenses?q=garden`);
  await expect(page.getByText("garden chairs").first()).toBeVisible();

  // Back to the start and in again: the same demo.
  await page.goto(`${served("/demo/groups")}`);
  await page.getByRole("button", { name: "Leave the demo" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Share expenses without the arguing.");
  expect(await startDemo(page)).toBe(home);
  await page.goto(`${home}/expenses?q=garden`);
  await expect(page.getByText("garden chairs").first()).toBeVisible();
}

export async function checkTwoVisitors(page: Page, browser: Browser, layout: Layout, options: Parameters<Browser["newContext"]>[0]): Promise<void> {
  const other = await (await browser.newContext(options)).newPage();
  const mine = await startDemo(page);
  const theirs = await startDemo(other);
  await add(page, layout, "50 garden chairs");
  await expect(page.getByText("garden chairs").first()).toBeVisible();
  await other.goto(`${theirs}/expenses?q=garden`);
  await expect(bar(other)).toBeVisible();
  await expect(other.getByText(/No expenses/i).first()).toBeVisible();
  await page.goto(`${mine}/expenses?q=garden`);
  await expect(page.getByText("garden chairs").first()).toBeVisible();
  await other.context().close();
}

/** The demo's cookie is thrown away: for the server this browser then has none, as after 24 hours. */
export async function endDemo(context: BrowserContext): Promise<void> {
  await context.clearCookies({ name: "sharelo_demo" });
}

export async function checkEnded(page: Page): Promise<void> {
  await startDemo(page);
  await endDemo(page.context());
  await page.goto(served("/demo/groups"));
  await expect(page.getByRole("heading", { name: "This demo has ended" })).toBeVisible();
  await page.getByRole("button", { name: "Start a new one" }).click();
  await expect(page).toHaveURL(/\/demo\/g\/\d+\/expenses$/, { timeout: 60_000 });
  await expect(bar(page)).toBeVisible();
}

const folder = path.resolve(process.cwd(), "../docs/screenshots/085");

/** Light and dark of what is open. */
export async function shots(page: Page, layout: Layout, name: string, fullPage = false): Promise<void> {
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    // Pictures below the fold load only when they are near.
    if (fullPage) {
      await page.evaluate(() => document.querySelectorAll("img").forEach((i) => (i.loading = "eager")));
      await page.waitForLoadState("networkidle");
    }
    await page.screenshot({ path: path.join(folder, `${layout}-${name}-${scheme}.png`), fullPage });
  }
  await page.emulateMedia({ colorScheme: "light" });
}

/** The landing page as the server sends it when sign-up is closed: the same page without the parts it cuts out. */
export async function closeSignUp(page: Page): Promise<void> {
  await page.route(served("/"), async (route) => {
    const answer = await route.fetch();
    const html = (await answer.text()).replace(/<!--sign-up-->[\s\S]*?<!--\/sign-up-->/g, "");
    await route.fulfill({ response: answer, body: html });
  });
}

export async function takeAllShots(page: Page, layout: Layout): Promise<void> {
  await page.goto(served("/"));
  await expect(page.getByRole("link", { name: "Create account" }).first()).toBeVisible();
  await shots(page, layout, "landing-open");
  await shots(page, layout, "landing-whole", true);
  await closeSignUp(page);
  await page.goto(served("/"));
  await expect(page.getByRole("link", { name: "Create account" })).toHaveCount(0);
  await shots(page, layout, "landing-closed");
  await page.unroute(served("/"));

  const home = await startDemo(page);
  await expect(page.getByText("Corner market").or(page.getByText("Corner bakery")).first()).toBeVisible();
  await shots(page, layout, "demo-expenses");
  await page.goto(`${home}/insights`);
  await expect(page.getByText("Food and drink").first()).toBeVisible();
  await page.waitForLoadState("networkidle");
  await shots(page, layout, "demo-insights");
  await page.goto(served("/demo/groups"));
  await page.getByText("Lisbon").first().click();
  await expect(page.getByText(/today/i).first()).toBeVisible();
  await page.waitForLoadState("networkidle");
  await shots(page, layout, "demo-trip");
  await page.goto(served("/demo/import"));
  await expect(page.getByText("Not in the demo: importing needs an account.")).toBeVisible();
  await shots(page, layout, "demo-refused");
  await endDemo(page.context());
  await page.goto(served("/demo/groups"));
  await expect(page.getByRole("heading", { name: "This demo has ended" })).toBeVisible();
  await shots(page, layout, "demo-ended");
}
