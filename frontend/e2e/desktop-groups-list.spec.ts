import path from "node:path";

import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { loginAsFixtureUser, resetFixture } from "./helpers";
import { groupId, openBalanceIn } from "./groupsListSeed";

// Ticket 056 on desktop (1440×900): the overview tables, the filter row and the sidebar.
test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(() => resetFixture("--with-group-list"));

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/056");

async function snap(page: Page, name: string) {
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await page.screenshot({ path: path.join(SHOTS, `desktop-${name}-${mode}.png`) });
  }
  await page.emulateMedia({ colorScheme: "light" });
}

const sidebar = (page: Page) => page.getByRole("navigation", { name: "Sidebar" });

test("test_desktop_groups_overview_sections_filters_and_hide", async ({ page }) => {
  await loginAsFixtureUser(page);
  const main = page.getByRole("table", { name: "Main group" });
  await expect(main.getByTestId("main-tag")).toHaveText("Main · Home");
  await expect(page.getByRole("table", { name: "Active groups" }).getByTestId("group-row")).toHaveCount(1);
  await expect(page.getByTestId("section-settled")).toHaveText("Settled · 12");
  await expect(page.getByTestId("section-settled")).toHaveAttribute("aria-expanded", "false");
  await expect(page.getByTestId("section-hidden")).toHaveText("Hidden · 1");
  // sidebar: same sections, Settled collapsed
  await expect(sidebar(page).getByTestId("sidebar-group").first()).toHaveAttribute("data-group", "Home");
  await expect(sidebar(page).getByTestId("sidebar-section-settled")).toHaveText("Settled · 12");
  await snap(page, "01-overview-sections");

  // Filter row: type + year + status; the main group stays on top.
  const filters = page.getByTestId("group-filter-row");
  await filters.getByLabel("Type").selectOption("trip");
  await filters.getByLabel("Year").selectOption("2025");
  await filters.getByLabel("Status").selectOption("settled");
  // Home is neither a trip nor settled: it would be filtered out, but stays first with its tag.
  await expect(main.locator('[data-group="Home"]')).toBeVisible();
  await expect(main.getByTestId("main-tag")).toHaveText("Main · Home");
  await expect(page.getByTestId("group-row").first()).toHaveAttribute("data-group", "Home");
  await expect(page.getByTestId("section-settled")).toHaveText("Settled · 6");
  await snap(page, "02-filter-row");
  await filters.getByRole("button", { name: "Clear all" }).click();

  // Settled expanded in the overview and, with more than 10, by year in the sidebar.
  await page.getByTestId("section-settled").click();
  await expect(page.getByRole("table", { name: "Settled groups" }).getByTestId("group-row")).toHaveCount(12);
  await sidebar(page).getByTestId("sidebar-section-settled").click();
  await expect(sidebar(page).getByTestId("sidebar-section-2025")).toHaveText("2025 · 6");
  await sidebar(page).getByTestId("sidebar-section-2025").click();
  await expect(sidebar(page).locator('[data-group="Pisa"]')).toBeVisible();
  await snap(page, "03-settled-expanded");

  // Hide from the Settled table, then the Hidden section.
  await page.getByRole("button", { name: "Hide Cork" }).click();
  await expect(page.getByTestId("section-hidden")).toHaveText("Hidden · 2");
  await page.getByTestId("section-hidden").click();
  await expect(page.getByRole("table", { name: "Hidden groups" }).getByTestId("group-row")).toHaveCount(2);
  await snap(page, "04-hidden-expanded");
  await page.getByRole("button", { name: "Unhide Cork" }).click();
  await expect(page.getByTestId("section-hidden")).toHaveText("Hidden · 1");

  // An open balance brings a settled group back to Active.
  await openBalanceIn(page, "Pisa", "2025-09-27");
  await page.reload();
  await expect(page.getByRole("table", { name: "Active groups" }).locator('[data-group="Pisa"]')).toHaveCount(1);

  // Sidebar search.
  await sidebar(page).getByRole("searchbox", { name: "Search groups in the sidebar" }).fill("osl");
  await expect(sidebar(page).getByTestId("sidebar-group")).toHaveCount(2);
  await expect(sidebar(page).locator('[data-group="Oslo"]')).toBeVisible();
});

test("test_desktop_group_settings_type_and_hide", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${await groupId(page, "Faro")}/settings?section=group`);
  const type = page.getByRole("combobox", { name: "Group type" });
  await expect(type).toHaveValue("trip");
  await type.selectOption("other");
  await expect(type).toHaveValue("other");
  await page.goto("/groups");
  await page.getByTestId("section-settled").click();
  const faro = page.getByRole("table", { name: "Settled groups" }).getByRole("row").filter({ has: page.locator('[data-group="Faro"]') });
  await expect(faro.getByRole("cell").nth(1)).toHaveText("Other");
});
