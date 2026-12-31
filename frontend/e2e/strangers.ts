// Ticket 084 in the browser, shared by the phone and desktop specs. Seed: `e2e_reset --with-operator`.
import path from "node:path";

import type { Browser, Page } from "@playwright/test";

import { backendPort } from "../playwright.config";
import { expect } from "./fixtures";
import { apiCall, loginAs, worker } from "./helpers";
import { addByLine, waiting } from "./offline";

export type Layout = "phone" | "desktop";
export const NORA = "nora@example.com";
export const UMA = "uma@example.com";
const FULL = "Not sent yet: 300 expenses were added today, the most for one day.";

/** Django itself: the operator's pages are not part of the app, so vite does not serve them. */
const operatorUrl = (path: string) => `http://localhost:${backendPort(worker())}/admin/${path}`;

/** The operator in a browser of their own. */
export async function operator(browser: Browser, viewport?: { width: number; height: number }): Promise<Page> {
  const page = await (await browser.newContext({ viewport: viewport ?? { width: 1440, height: 900 } })).newPage();
  await page.goto(operatorUrl("accounts/"));
  await page.getByLabel("Username").fill("operator@example.com");
  await page.getByLabel("Password").fill("password1234");
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page.getByRole("heading", { name: "Accounts", exact: true })).toBeVisible();
  return page;
}

const accountRow = (page: Page, email: string) => page.getByRole("row").filter({ hasText: email });

async function mainGroup(page: Page): Promise<number> {
  const me = (await apiCall(page, "GET", "/me")) as { profile: { main_group_id: number } };
  return me.profile.main_group_id;
}

export async function openFullDay(page: Page) {
  await loginAs(page, NORA);
  const id = await mainGroup(page);
  await page.goto(`/g/${id}/expenses`);
  await expect(page.getByText("Entry 300")).toBeVisible();
  await addByLine(page, "7.50 one too many");
  await expect(waiting(page)).toHaveCount(1);
  await expect(waiting(page)).toContainText(FULL);
  return id;
}

/** The day is full: nothing typed is lost, the reason is there, and it goes out once the operator lifts the limit. */
export async function checkTheDayIsFull(page: Page, browser: Browser) {
  const id = await openFullDay(page);
  const stored = async () => (await apiCall(page, "GET", `/groups/${id}/expenses/`)).count as number;
  expect(await stored()).toBe(300);
  await expect(waiting(page)).toContainText("one too many");
  await page.reload();
  await expect(waiting(page)).toContainText(FULL);

  const boss = await operator(browser);
  await expect(accountRow(boss, NORA)).toContainText("300");
  await accountRow(boss, NORA).getByRole("button", { name: "No limits" }).click();
  await expect(accountRow(boss, NORA)).toContainText("no limits");

  // Saving it again asks at once; by itself the app asks once an hour.
  await waiting(page).getByRole("button").click();
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(waiting(page)).toHaveCount(0);
  expect(await stored()).toBe(301);
}

/** Blocked while the app is open: the next page is the sign-in page, which says why after the right password. */
export async function checkBlocked(page: Page, browser: Browser) {
  await loginAs(page, UMA);
  const id = await mainGroup(page);
  const boss = await operator(browser);
  await accountRow(boss, UMA).getByRole("button", { name: "Block" }).click();
  await expect(accountRow(boss, UMA)).toContainText("blocked");

  await page.goto(`/g/${id}/expenses`);
  await expect(page).toHaveURL(/\/login$/);
  await page.getByLabel("Email").fill(UMA);
  await page.getByLabel("Password").fill("password1234");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toHaveText("This account is blocked. Contact the operator: ada@example.com");

  const bea = await (await browser.newContext()).newPage();
  await loginAs(bea, "b@example.com");
  await bea.goto(`/g/${id}/expenses`);
  await expect(bea.getByText("Uma's flat").first()).toBeVisible();
}

export async function checkSignUpCloses(page: Page, browser: Browser) {
  await page.goto("/login");
  await expect(page.getByRole("button", { name: "Create account" })).toBeVisible();
  const boss = await operator(browser);
  await boss.getByRole("button", { name: "Close sign-up now" }).click();
  await expect(boss.getByText("Closed on this page.")).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Create account" })).toHaveCount(0);
  await page.goto("/join/e2e-rome-token");
  await expect(page.getByRole("heading", { name: "Join Rome trip" })).toBeVisible();
  await page.goto("/login");
  await expect(page.getByRole("button", { name: "Create account" })).toBeVisible();
}

/** Signed out, from the sign-in page, back and forth. */
export async function checkLegalPages(page: Page) {
  await page.goto("/login");
  await page.getByTestId("legal-links").getByRole("link", { name: "Privacy" }).click();
  await expect(page).toHaveURL(/\/privacy$/);
  await expectOperator(page);
  await expect(page.getByText("The operator of this server can technically read everything")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Your rights" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Your right to object" })).toBeVisible();
  await page.getByTestId("legal-links").getByRole("link", { name: "Terms" }).click();
  await expect(page).toHaveURL(/\/terms$/);
  await expect(page.getByText(/300 expenses a day, 10,000 imported rows a day/)).toBeVisible();
  await expectOperator(page);
  await expect(page.getByText("You are at least 16 years old if you create an account.")).toBeVisible();
}

/** A line each, from the settings in playwright.config.ts (090). */
async function expectOperator(page: Page) {
  for (const line of ["Ada Example.", "Address: Example Street 1, 20100 Milan.", "Company number: MI-1234567.", "Contact: ada@example.com"])
    await expect(page.getByText(line, { exact: true })).toBeVisible();
}

/** Both pages with everything set, and as a private person's server shows them (090). */
export async function legalShots(page: Page, layout: Layout) {
  const save = async (name: string) => {
    for (const scheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      await page.screenshot({ path: path.resolve(process.cwd(), `../docs/screenshots/090/${layout}-${name}-${scheme}.png`), fullPage: true });
    }
    await page.emulateMedia({ colorScheme: "light" });
  };
  for (const name of ["privacy", "terms"]) {
    await page.goto(`/${name}`);
    await expectOperator(page);
    await save(name);
  }
  // Only the answer is changed: the two optional settings empty.
  await page.route("**/api/about/", async (route) => {
    const answer = await route.fetch();
    await route.fulfill({ response: answer, json: { ...(await answer.json()), operator_address: null, operator_register: null } });
  });
  for (const name of ["privacy", "terms"]) {
    await page.goto(`/${name}`);
    await expect(page.getByText("Ada Example.", { exact: true })).toBeVisible();
    await expect(page.getByText(/^(Address|Company number):/)).toHaveCount(0);
    await save(`${name}-without-optional`);
  }
}

export async function openUnconfirmed(page: Page) {
  await loginAs(page, UMA);
  const id = await mainGroup(page);
  await page.goto(`/g/${id}/settings`);
  await expect(page.getByTestId("confirm-first").first()).toContainText("Then you can invite people.");
  await expect(page.getByTestId("share-url")).toHaveCount(0);
}

export async function strangerShots(page: Page, browser: Browser, layout: Layout) {
  const save = async (what: Page, name: string, fullPage = false) => {
    await what.waitForLoadState("networkidle");
    for (const scheme of ["light", "dark"] as const) {
      await what.emulateMedia({ colorScheme: scheme });
      await what.screenshot({ path: path.resolve(process.cwd(), `../docs/screenshots/084/${layout}-${name}-${scheme}.png`), fullPage });
    }
    await what.emulateMedia({ colorScheme: "light" });
  };
  await page.goto("/login");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByTestId("accept-terms")).toBeVisible();
  await save(page, "sign-up");

  await openFullDay(page);
  await save(page, "day-is-full");
  await page.context().clearCookies();

  await openUnconfirmed(page);
  await save(page, "unconfirmed");
  const boss = await operator(browser, page.viewportSize()!);
  await save(boss, "operator-accounts", true);
  await boss.goto(operatorUrl("health/"));
  await save(boss, "operator-health", true);
  await boss.goto(operatorUrl("accounts/"));
  await accountRow(boss, UMA).getByRole("button", { name: "Block" }).click();
  await expect(accountRow(boss, UMA)).toContainText("blocked");
  await page.goto("/login");
  await page.getByLabel("Email").fill(UMA);
  await page.getByLabel("Password").fill("password1234");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toContainText("This account is blocked.");
  await save(page, "blocked");
}
