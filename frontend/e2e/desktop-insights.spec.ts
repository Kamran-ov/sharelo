import path from "node:path";

import type { Locator, Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { apiCall, HOME, homeScope, loginAsFixtureUser, resetFixture, seedExpense } from "./helpers";

// Ticket 054: Insights as a desktop dashboard at 1440×900 (`desktop` project; own size here).
// Figures from `e2e_reset --with-insights` (literal dates, docs/e2e.md 027): November 2026 =
// 1,672.80, Fixed 950.00, Rome trip 1,620.00 over 5 days in July 2026.
test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(({ page }) => homeScope(page));
test.beforeEach(() => resetFixture("--with-insights"));

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/054");
const NOV = "view=month&period=2026-11";

async function snap(page: Page, name: string) {
  await page.mouse.move(0, 0); // no tooltip left under the pointer
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await page.screenshot({ path: path.join(SHOTS, `${name}-${mode}.png`) });
  }
  await page.emulateMedia({ colorScheme: "light" });
}

async function open(page: Page, query = NOV, group = HOME) {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${group}/insights${query ? `?${query}` : ""}`);
  await expect(page.getByTestId("kpi-strip")).toBeVisible();
}

/** "Food and drink · 486.40 · 29%" (desktop) and "Food and drink: 486.40" (phone) → name → amount. */
async function barAmounts(bars: Locator, separator: RegExp): Promise<Record<string, string>> {
  const labels = await bars.evaluateAll((els) => els.map((e) => e.getAttribute("aria-label") ?? ""));
  return Object.fromEntries(labels.map((l) => l.split(separator).slice(0, 2)));
}

async function romeId(page: Page): Promise<number> {
  const groups = (await apiCall(page, "GET", "/groups/")) as { id: number; name: string }[];
  return groups.find((g) => g.name === "Rome trip")!.id;
}

test("test_kpi_strip_over_time_and_where_it_went_are_in_the_first_viewport_at_1440x900", async ({ page }) => {
  await open(page);
  await expect(page.getByTestId("kpi-total")).toHaveText("1,672.80");
  for (const id of ["kpi-strip", "over-time", "where-it-went"]) {
    const box = await page.getByTestId(id).boundingBox();
    expect(box, id).not.toBeNull();
    expect(box!.y, id).toBeGreaterThanOrEqual(0);
    expect(box!.y + box!.height, `${id} bottom`).toBeLessThanOrEqual(900);
  }
  expect(await page.evaluate(() => window.scrollY)).toBe(0);
  await snap(page, "HomeMonth");
});

test("test_desktop_numbers_equal_phone_numbers", async ({ page }) => {
  // KEY (054): no period in the URL, so each layout picks its default; a desktop that picked
  // another default (e.g. the year) shows another label and total here. Today's expense makes
  // the current month non-empty.
  await loginAsFixtureUser(page);
  await seedExpense(page, { amount_cents: 4321 });
  await page.goto(`/g/${HOME}/insights`);
  const desktopPeriod = await page.getByTestId("period").textContent();
  await expect(page.getByTestId("kpi-total")).not.toHaveText("0.00");
  const desktopTotal = await page.getByTestId("kpi-total").textContent();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByTestId("hero-total")).toBeVisible();
  await expect(page.getByTestId("period")).toHaveText(desktopPeriod!);
  await expect(page.getByTestId("hero-total")).toHaveText(desktopTotal!);

  // A fixed period: every Where-it-went bar and Fixed agree too.
  await page.goto(`/g/${HOME}/insights?${NOV}`);
  await expect(page.getByTestId("hero-total")).toHaveText("1,672.80");
  const phoneBars = await barAmounts(page.getByRole("region", { name: "Where it went" }).getByRole("link"), /: /);
  await expect(page.getByRole("region", { name: "Fixed vs flexible" })).toContainText("Fixed 950.00");
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(page.getByTestId("kpi-total")).toHaveText("1,672.80");
  const desktopBars = await barAmounts(page.getByTestId("where-it-went").getByTestId("ranked-bar").getByRole("button"), / · /);
  expect(desktopBars).toEqual(phoneBars);
  await expect(page.getByRole("region", { name: "Fixed vs flexible" })).toContainText("Fixed 950.00");
});

test("test_category_drill_down_opens_a_side_panel_whose_totals_match", async ({ page }) => {
  await open(page);
  await page.getByRole("button", { name: /^Food and drink · 486\.40/ }).click();
  const panel = page.getByTestId("category-panel");
  await expect(panel).toBeVisible();
  await expect(page).toHaveURL(/panel=category%3A\d+%3A%3Alines/);
  await expect(panel.getByTestId("panel-figure")).toContainText("486.40");
  await expect(panel.getByRole("list", { name: "Sub-categories" }).getByRole("button").first()).toBeVisible();
  await expect(panel.getByTestId("panel-footer")).toHaveText("486.40");
  await snap(page, "DrillDown");
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("side-panel")).toHaveCount(0);
});

test("test_fixed_opens_its_expenses_and_the_footer_equals_fixed", async ({ page }) => {
  await open(page);
  await page.getByRole("button", { name: "Fixed: 950.00, show expenses" }).click();
  const panel = page.getByTestId("fixed-panel");
  await expect(panel.getByTestId("panel-figure")).toContainText("950.00");
  await expect(panel.getByTestId("panel-footer")).toHaveText("950.00");
});

test("test_year_view", async ({ page }) => {
  await open(page);
  await page.getByRole("group", { name: "Period" }).getByRole("button", { name: "Year" }).click();
  await expect(page.getByTestId("period")).toHaveText("2026");
  await expect(page.getByTestId("kpi-total")).toHaveText("4,899.40");
  await snap(page, "HomeYear");
});

test("test_trip_group_shows_by_day", async ({ page }) => {
  await page.addInitScript(() => {
    try {
      window.localStorage.setItem("sharelo.insights.scope", "group");
    } catch {
      // storage blocked: the spec fails on the title below
    }
  });
  await loginAsFixtureUser(page);
  await page.goto(`/g/${await romeId(page)}/insights`);
  await expect(page.getByTestId("insights-title")).toHaveText("Rome trip");
  await expect(page.getByTestId("period")).toHaveText("July 2026");
  await expect(page.getByRole("region", { name: "By day" })).toBeVisible();
  await expect(page.getByTestId("kpi-average")).toHaveText("324.00");
  await snap(page, "TripByDay");
});

test("test_empty_period", async ({ page }) => {
  await open(page, "view=month&period=2023-06");
  await expect(page.getByTestId("insights-empty")).toHaveText("Nothing spent in June 2023 yet.");
  await expect(page.getByTestId("kpi-total")).toHaveText("0.00");
  await snap(page, "Empty");
});
