import path from "node:path";

import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, homeScope, loginAs, resetFixture } from "./helpers";

// 051: these journeys are Home Insights; the tab now opens "This group" by default.
test.beforeEach(({ page }) => homeScope(page));

// Ticket 036. Sol has no group yet, so the "Just me" group made here becomes Sol's main group
// (Home) and Insights speak of "my spending".
test.beforeEach(() => resetFixture("--with-solo"));

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/036");

async function snap(page: Page, name: string) {
  await expectNoHorizontalScroll(page);
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`) });
}

const nav = (page: Page) => page.getByRole("navigation", { name: "Group" });

test("test_just_me_group_tracks_spending_until_a_person_is_added", async ({ page }) => {
  await loginAs(page, "solo@example.com");

  // Create "Just me".
  await page.getByRole("button", { name: "New group" }).click();
  await page.getByRole("button", { name: "Just me (personal tracker)" }).click();
  await page.getByLabel("Name").fill("My spending");
  await snap(page, "01-new-group-just-me");
  await page.getByRole("button", { name: "Create group" }).click();
  await expect(page).toHaveURL(/\/g\/\d+\/expenses$/);

  // Nav without Balances; hero is the month's spending.
  await expect(nav(page).getByRole("link", { name: "Balances" })).toHaveCount(0);
  await expect(nav(page).getByRole("link", { name: "Insights" })).toBeVisible();
  await expect(page.getByTestId("hero-label")).toHaveText("Spent this month");

  // Four fields only.
  await page.getByLabel("Add expense").click();
  const sheet = page.getByRole("dialog", { name: "New expense" });
  await expect(sheet.getByText("Who paid")).toHaveCount(0);
  await expect(sheet.getByText("Who it's for")).toHaveCount(0);
  await sheet.getByLabel(/Amount/).fill("12,50");
  await sheet.getByLabel("Description").fill("Book");
  await snap(page, "02-add-expense-four-fields");
  await sheet.getByRole("button", { name: "Save", exact: true }).click();
  const row = page.getByTestId("expense-row").filter({ hasText: "Book" });
  await expect(row).toContainText("12.50");
  await expect(row).not.toContainText(/you lent|you owe|personal|you paid/);
  await expect(page.getByTestId("hero-total")).toHaveText("12.50 EUR");
  await snap(page, "03-expenses-solo");

  // Insights: my spending.
  await nav(page).getByRole("link", { name: "Insights" }).click();
  await expect(page.getByText(/Home \+ linked trips · my spending/)).toBeVisible();
  await snap(page, "04-insights-my-spending");

  // Groups list tag.
  await page.getByRole("link", { name: "Groups" }).first().click();
  await expect(page.getByRole("link", { name: /My spending/ })).toContainText("just you");
  await snap(page, "05-groups-just-you");
  await page.getByRole("link", { name: /My spending/ }).click();

  // Add a person: the group becomes shared and Balances appears.
  await nav(page).getByRole("link", { name: "Settings" }).click();
  await expect(page.getByText("The group becomes shared. Past expenses stay yours.")).toBeVisible();
  await snap(page, "06-settings-add-person-note");
  await page.getByLabel("Add person").fill("Zoe");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByText("Zoe · not joined yet")).toBeVisible();
  await expect(nav(page).getByRole("link", { name: "Balances" })).toBeVisible();
  await nav(page).getByRole("link", { name: "Expenses" }).click();
  await expect(page.getByTestId("hero-label")).toContainText("Overall");
  // The solo-era expense stays personal.
  await expect(page.getByTestId("expense-row").filter({ hasText: "Book" })).toContainText("personal");
  await snap(page, "07-shared-after-add-person");
});
