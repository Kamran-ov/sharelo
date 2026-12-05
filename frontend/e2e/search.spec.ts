import path from "node:path";

import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, HOME, loginAsFixtureUser, resetFixture } from "./helpers";

// Ticket 032. `e2e_reset --with-search`: Esselunga in four spellings, 2024-12-31 (2500) and in
// 2025 on 01-01 (1800), 03-04 (6000) and 11-20 (4000), each 50/50; "Café Rossi" 3.50.
test.beforeEach(() => resetFixture("--with-search"));

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/032");

async function snap(page: Page, name: string) {
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await page.screenshot({ path: path.join(SHOTS, `${name}-${mode}.png`) });
  }
  await page.emulateMedia({ colorScheme: "light" });
}

const rows = (page: Page) => page.getByTestId("expense-row");

test("test_search_and_filters_total_the_results", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/expenses`);
  await page.getByRole("searchbox", { name: "Search expenses" }).fill("esselunga");
  await expect(page).toHaveURL(/q=esselunga/);
  await expect(rows(page)).toHaveCount(4);
  await expect(page.getByTestId("result-bar")).toHaveText("4 expenses · 143.00 · our share 143.00 EUR");
  await expectNoHorizontalScroll(page);
  await snap(page, "search");

  await page.getByRole("button", { name: "Filters" }).click();
  const sheet = page.getByRole("dialog", { name: "Filters" });
  await sheet.getByLabel("From date").fill("2025-01-01");
  await sheet.getByLabel("To date").fill("2025-12-31");
  await sheet.getByRole("button", { name: "Bank", exact: true }).click();
  await expect(sheet).toBeVisible();
  await snap(page, "filter-sheet");
  await sheet.getByRole("button", { name: "Any", exact: true }).click();
  await sheet.getByRole("button", { name: "Show results" }).click();

  await expect(page.getByTestId("chip-date")).toHaveText(/^(2025|Last year)/); // a calendar year is named by its preset when it is one
  await expect(rows(page)).toHaveCount(3);
  await expect(page.getByTestId("result-bar")).toHaveText("3 expenses · 118.00 · our share 118.00 EUR");
  await expect(page.getByText("ESSELUNGA SPA 4417")).toHaveCount(1); // the 2024-12-31 row is out
  await expectNoHorizontalScroll(page);
  await snap(page, "result-bar");

  await page.getByRole("button", { name: /Remove filter (2025|Last year)/ }).click();
  await expect(rows(page)).toHaveCount(4);
  await expect(page.getByTestId("result-bar")).toHaveText("4 expenses · 143.00 · our share 143.00 EUR");
});

test("test_search_ignores_accents", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/expenses?q=cafe`);
  await expect(rows(page)).toHaveCount(1);
  await expect(page.getByText("Café Rossi")).toBeVisible();
  await page.getByRole("button", { name: "Remove filter “cafe”" }).click();
  await expect(page.getByTestId("result-bar")).toHaveCount(0);
  await expect(page.getByRole("searchbox", { name: "Search expenses" })).toHaveValue("");
});
