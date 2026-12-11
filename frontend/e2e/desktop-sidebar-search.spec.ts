import path from "node:path";

import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { apiCall, HOME, loginAsFixtureUser, resetFixture, seedExpense } from "./helpers";

// Ticket 059: the resizable sidebar, one search box on Expenses, Sign out in the sidebar (1440×900).
test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(() => resetFixture());

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/059");
// Cut with an ellipsis at the default 248 px (next to its "just you" tag), whole at 400 px.
const LONG = "Weekend in Saint-Jean-de-Luz";

async function snap(page: Page, name: string) {
  await page.mouse.move(0, 0);
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await page.screenshot({ path: path.join(SHOTS, `${name}-${mode}.png`) });
  }
  await page.emulateMedia({ colorScheme: "light" });
}

const sidebar = (page: Page) => page.getByRole("navigation", { name: "Sidebar" });

async function box(page: Page, selector: string) {
  const b = await page.locator(selector).first().boundingBox();
  if (!b) throw new Error(`no box for ${selector}`);
  return b;
}

// KEY (e2e half; the vitest half is src/desktop/expenses.desktop.test.tsx): exactly one expense
// search box on the desktop Expenses page — fails while the filter row has its own Search field.
test("test_expenses_page_has_one_search_box", async ({ page }) => {
  await loginAsFixtureUser(page);
  await seedExpense(page, { description: "Rent" });
  await seedExpense(page, { description: "Pizza night" });
  await page.goto(`/g/${HOME}/expenses`);
  const table = page.getByRole("table", { name: "Expenses" });
  await expect(table.locator("tbody tr[data-row]")).toHaveCount(2);
  await expect(page.getByRole("search", { name: "Filters" })).toBeVisible();
  const outsideSidebar = page.locator('input[type="search"]:not(nav[aria-label="Sidebar"] *)');
  await expect(outsideSidebar).toHaveCount(1);
  const search = page.getByRole("searchbox", { name: "Search", exact: true });
  await expect(search).toHaveCount(1);

  await page.keyboard.press("/");
  await expect(search).toBeFocused();
  await search.pressSequentially("Rent");
  await expect(page).toHaveURL(/[?&]q=Rent/);
  await expect(table.locator("tbody tr[data-row]")).toHaveCount(1);
  await expect(page.getByRole("list", { name: "Other filters" })).toContainText("“Rent”");
  await expect(search).toHaveValue("Rent");
  await snap(page, "expenses-one-search");

  await page.getByRole("search", { name: "Filters" }).getByRole("button", { name: "Clear all" }).click();
  await expect(page).not.toHaveURL(/q=/);
  await expect(search).toHaveValue("");
  await expect(table.locator("tbody tr[data-row]")).toHaveCount(2);
});

test("test_sidebar_width_survives_a_reload", async ({ page }) => {
  await loginAsFixtureUser(page);
  await apiCall(page, "POST", "/groups/", { name: LONG, currency: "EUR" });
  await page.goto(`/g/${HOME}/expenses`);
  const nav = sidebar(page);
  const handle = nav.getByRole("separator", { name: "Resize sidebar" });
  const start = await handle.boundingBox();
  if (!start) throw new Error("no handle");
  const navBox = await box(page, 'nav[aria-label="Sidebar"]');
  expect(Math.round(navBox.width)).toBe(248);
  const cut = nav.locator(`[data-testid="sidebar-group"][data-group="${LONG}"] a span.truncate`);
  expect(await cut.evaluate((el) => el.scrollWidth > el.clientWidth)).toBe(true);
  await expect(nav.locator(`[data-testid="sidebar-group"][data-group="${LONG}"] a`)).toHaveAttribute("title", LONG);
  await page.mouse.move(start.x + start.width / 2, start.y + 200);
  await page.mouse.down();
  await page.mouse.move(navBox.x + 300, start.y + 200, { steps: 5 });
  await page.mouse.move(navBox.x + 400, start.y + 200, { steps: 5 });
  await page.mouse.up();
  await expect.poll(async () => Math.round((await box(page, 'nav[aria-label="Sidebar"]')).width)).toBe(400);

  await page.reload();
  await expect.poll(async () => Math.abs((await box(page, 'nav[aria-label="Sidebar"]')).width - 400)).toBeLessThanOrEqual(1);
  const label = nav.locator(`[data-testid="sidebar-group"][data-group="${LONG}"] a span.truncate`);
  await expect(label).toHaveText(LONG);
  expect(await label.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);

  // Nothing is covered by the wider sidebar: the top bar and main start where it ends, also with
  // a SidePanel open.
  const check = async () => {
    const n = await box(page, 'nav[aria-label="Sidebar"]');
    const header = await box(page, '[data-testid="desktop-shell"] > div > header');
    const main = await box(page, '[data-testid="desktop-shell"] main');
    expect(n.x + n.width).toBeLessThanOrEqual(header.x + 0.5);
    expect(n.x + n.width).toBeLessThanOrEqual(main.x + 0.5);
  };
  await check();
  await page.getByRole("button", { name: "Add expense" }).click();
  await expect(page.getByTestId("side-panel")).toBeVisible();
  await check();
  await page.keyboard.press("Escape");
  await snap(page, "wide-sidebar");

  await handle.dblclick();
  await expect.poll(async () => Math.round((await box(page, 'nav[aria-label="Sidebar"]')).width)).toBe(248);
  expect(await page.evaluate(() => window.localStorage.getItem("sharelo.sidebar.width"))).toBeNull();
});

test("test_sign_out_from_the_sidebar", async ({ page }) => {
  await loginAsFixtureUser(page);
  for (const where of [`/g/${HOME}/expenses`, `/g/${HOME}/insights`, "/settings"]) {
    await page.goto(where);
    await expect(sidebar(page).getByRole("button", { name: "Sign out" })).toBeVisible();
  }
  // The groups overview header no longer has its own.
  await page.goto("/groups");
  await expect(page.locator("[data-desktop-screen=groups]").getByRole("button", { name: /Sign out/ })).toHaveCount(0);

  await page.goto(`/g/${HOME}/insights`);
  await expect(sidebar(page).getByTestId("sidebar-name")).toBeVisible();
  await snap(page, "sidebar-account");
  await sidebar(page).getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
  const me = (await apiCall(page, "GET", "/me")) as { authenticated: boolean; profile: unknown };
  expect(me.authenticated).toBe(false);
  expect(me.profile).toBeNull();
});
