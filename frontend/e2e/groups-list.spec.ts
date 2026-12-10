import path from "node:path";

import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, loginAsFixtureUser, resetFixture } from "./helpers";
import { groupId, openBalanceIn } from "./groupsListSeed";

// Ticket 056 on the phone (390×844). Alice's list from `e2e_reset --with-group-list`: Home (main),
// Lisbon (open balance → Active), twelve settled trips of 2024/2025, Oslo hidden by Alice.
test.beforeEach(() => resetFixture("--with-group-list"));

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/056");

async function snap(page: Page, name: string) {
  await expectNoHorizontalScroll(page);
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await page.screenshot({ path: path.join(SHOTS, `phone-${name}-${mode}.png`), fullPage: true });
  }
  await page.emulateMedia({ colorScheme: "light" });
}

const rows = (page: Page) => page.getByTestId("group-row");
const region = (page: Page, name: string) => page.getByRole("region", { name, exact: true });

test("test_phone_groups_list_sections_filters_and_hide", async ({ page }) => {
  await loginAsFixtureUser(page);

  // Main group first with its own tag; Active; Settled and Hidden collapsed with their counts.
  await expect(rows(page).first()).toHaveAttribute("data-group", "Home");
  await expect(rows(page).first().getByTestId("main-tag")).toHaveText("Main · Home");
  await expect(region(page, "Active").getByTestId("group-row")).toHaveCount(1);
  await expect(region(page, "Active").getByTestId("group-row")).toHaveAttribute("data-group", "Lisbon");
  await expect(page.getByTestId("section-settled")).toHaveText("Settled · 12");
  await expect(page.getByTestId("section-settled")).toHaveAttribute("aria-expanded", "false");
  await expect(page.getByTestId("section-hidden")).toHaveText("Hidden · 1");
  await snap(page, "01-list-sections");

  // Filters: type + status + year combine; the main group stays first.
  await page.getByRole("button", { name: "Filters" }).click();
  const sheet = page.getByRole("dialog", { name: "Filter groups" });
  await sheet.getByRole("button", { name: "Trip" }).click();
  await sheet.getByRole("button", { name: "Settled", exact: true }).click();
  await sheet.getByLabel("Year").selectOption("2024");
  await snap(page, "02-filter-sheet");
  await sheet.getByRole("button", { name: /^Show \d+ groups?$/ }).click();
  await expect(rows(page).first()).toHaveAttribute("data-group", "Home");
  await expect(page.getByTestId("section-settled")).toHaveText("Settled · 6");
  await expect(region(page, "Active")).toHaveCount(0);
  await page.getByRole("button", { name: "Clear all" }).click();
  await expect(page.getByTestId("section-settled")).toHaveText("Settled · 12");

  // Expand Settled; the choice survives a reload.
  await page.getByTestId("section-settled").click();
  await expect(region(page, "Settled").getByTestId("group-row")).toHaveCount(12);
  await snap(page, "03-settled-expanded");
  await page.reload();
  await expect(page.getByTestId("section-settled")).toHaveAttribute("aria-expanded", "true");

  // A settled group gets an expense with an open balance: it moves to Active by itself.
  await openBalanceIn(page, "Bergen", "2024-03-03");
  await page.reload();
  await expect(region(page, "Active").locator('[data-group="Bergen"]')).toHaveCount(1);
  await expect(page.getByTestId("section-settled")).toHaveText("Settled · 11");

  // Hide from group settings, then Unhide from the Hidden section.
  await page.goto(`/g/${await groupId(page, "Cork")}/settings`);
  // controlled by the list query: it turns checked once the refetch answers
  await page.getByRole("checkbox", { name: "Hide this group from my list" }).click();
  await expect(page.getByRole("checkbox", { name: "Hide this group from my list" })).toBeChecked();
  await page.goto("/groups");
  await expect(page.getByTestId("section-hidden")).toHaveText("Hidden · 2");
  await page.getByTestId("section-hidden").click();
  await expect(region(page, "Hidden").getByTestId("group-row")).toHaveCount(2);
  await snap(page, "04-hidden-expanded");
  await region(page, "Hidden").locator('[data-group="Cork"]').getByRole("button", { name: "Unhide" }).click();
  await expect(page.getByTestId("section-hidden")).toHaveText("Hidden · 1");
  await expect(page.getByTestId("section-settled")).toHaveText("Settled · 11");
});

test("test_phone_settled_section_collapsed_by_default", async ({ page }) => {
  await loginAsFixtureUser(page);
  await expect(page.getByTestId("section-settled")).toHaveAttribute("aria-expanded", "false");
  await snap(page, "05-settled-collapsed");
});
