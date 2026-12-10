import path from "node:path";

import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { HOME, expectNoHorizontalScroll, loginAsFixtureUser, resetFixture, seedExpense } from "./helpers";

// Ticket 057 on the phone (390×844): Sort by, split type and amount in the filter sheet; no
// inline editing below 1024 px.
test.beforeEach(() => resetFixture());

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/057");
const rows = (page: Page) => page.getByTestId("expense-row");

test("test_phone_sort_and_new_filters_in_the_filter_sheet", async ({ page }) => {
  await loginAsFixtureUser(page);
  await seedExpense(page, { description: "Laptop", amount_cents: 120000, preset: "personal" });
  await seedExpense(page, { description: "Groceries run", amount_cents: 5000 });
  await seedExpense(page, { description: "Coffee", amount_cents: 300, preset: "personal" });
  await seedExpense(page, { description: "Shoes", amount_cents: 9000, preset: "personal" });
  await page.goto(`/g/${HOME}/expenses`);
  await expect(rows(page)).toHaveCount(4);

  await page.getByRole("button", { name: "Filters" }).click();
  const sheet = page.getByRole("dialog", { name: "Filters" });
  await sheet.getByRole("combobox", { name: "Sort by" }).selectOption("-amount");
  await sheet.getByRole("group", { name: "Split type" }).getByRole("button", { name: "Personal" }).click();
  await expect(sheet.getByLabel("Lowest amount")).toHaveAttribute("placeholder", "from 3.00");
  await sheet.getByLabel("Lowest amount").fill("50");
  await expectNoHorizontalScroll(page);
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await page.screenshot({ path: path.join(SHOTS, `phone-filter-sheet-${mode}.png`) });
  }
  await page.emulateMedia({ colorScheme: "light" });
  await sheet.getByRole("button", { name: "Show results" }).click();

  await expect(page).toHaveURL(/split_type=personal/);
  await expect(page).toHaveURL(/min_amount=5000/);
  await expect(page).toHaveURL(/sort=-amount/);
  await expect(rows(page)).toHaveCount(2);
  await expect(rows(page).nth(0)).toContainText("Laptop");
  await expect(rows(page).nth(1)).toContainText("Shoes");
  await expect(page.getByTestId("chip-split")).toHaveText(/Split: Personal/);
  await expect(page.locator("[data-testid^='month-20']")).toHaveCount(0); // no month headers under an amount sort

  // No inline editing on the phone: a tap opens the edit sheet, never a cell editor.
  await rows(page).nth(0).getByRole("button").last().click();
  await expect(page.getByRole("dialog", { name: "Edit expense" })).toBeVisible();
  await expect(page.getByRole("textbox", { name: /^Amount of / })).toHaveCount(0);
  await expect(page.locator("[data-editable]")).toHaveCount(0);
});
