import type { Page, TestInfo } from "@playwright/test";

import { expect, test } from "./fixtures";
import { apiCall, expectNoHorizontalScroll, HOME, loginAs, loginAsFixtureUser, resetFixture, shot } from "./helpers";

// Ticket 058 (phone): Settings → Categories. "Pets › Vet" is added, offered in the add-expense
// picker, shown in Insights once used, merged-dialog checked, then archived (gone from the
// picker, still on the row). Bea, Alice's partner in Home, sees it too.
test.beforeEach(() => resetFixture());

type Node = { id: number; name: string; own: boolean; children: Node[] };

async function both(page: Page, info: TestInfo, name: string) {
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await shot(page, info, "058", `-${name}-phone-${mode}`);
  }
  await page.emulateMedia({ colorScheme: "light" });
}

async function idOf(page: Page, name: string): Promise<number> {
  const tree = (await apiCall(page, "GET", "/categories/")) as Node[];
  // Own ones first: the default tree has a "Home › Pets" too.
  const all = tree.flatMap((p) => [p, ...p.children]);
  return (all.find((n) => n.name === name && n.own) ?? all.find((n) => n.name === name))!.id;
}

async function addPetsVet(page: Page) {
  await page.getByTestId("category-add").click();
  await page.getByTestId("category-name").fill("Pets");
  await page.getByRole("radio", { name: "paw" }).click();
  await page.getByRole("radio", { name: "Colour 3" }).click();
  await page.getByTestId("category-save").click();
  await expect(page.getByTestId("category-form")).toHaveCount(0);
  await page.getByTestId(`category-add-child-${await idOf(page, "Pets")}`).click();
  await page.getByTestId("category-name").fill("Vet");
  await page.getByTestId("category-save").click();
  await expect(page.getByTestId("category-form")).toHaveCount(0);
  await expect(page.getByTestId(`category-row-${await idOf(page, "Vet")}`)).toContainText("Vet");
}

test("test_pets_vet_offered_in_add_expense_shown_in_insights_then_archived", async ({ page }, testInfo) => {
  await loginAsFixtureUser(page);
  await page.getByTestId("groups-menu").click();
  await page.getByTestId("menu-settings").click();
  await page.getByTestId("settings-categories-link").click();
  await expect(page).toHaveURL(/\/settings\/categories$/);
  await addPetsVet(page);
  await expectNoHorizontalScroll(page);
  await both(page, testInfo, "categories");
  const vet = await idOf(page, "Vet");

  await page.goto(`/g/${HOME}/expenses`);
  await page.getByLabel("Add expense").click();
  await page.getByLabel(/Amount/).fill("42.00");
  await page.getByLabel("Description").fill("Vet visit");
  await page.getByRole("button", { name: /Uncategorized › General/ }).click();
  await page.getByRole("tab", { name: "Pets" }).click();
  await page.getByRole("option", { name: "Vet" }).click();
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByTestId("expense-row").filter({ hasText: "Vet visit" })).toContainText("Vet");

  await page.goto(`/g/${HOME}/insights`);
  await expect(page.getByText("Pets", { exact: true }).first()).toBeVisible();

  await page.goto("/settings/categories");
  await page.getByTestId(`category-merge-${vet}`).click();
  const dialog = page.getByRole("alertdialog");
  await dialog.getByTestId("merge-target").selectOption({ label: "Food and drink › Groceries" });
  await expect(dialog.getByTestId("merge-summary")).toContainText("Move 1 expense from Pets › Vet to Food and drink › Groceries?");
  await both(page, testInfo, "merge-dialog");
  await dialog.getByRole("button", { name: "Cancel" }).click();

  await page.getByTestId(`category-archive-${vet}`).click();
  await expect(page.getByTestId("categories-archived")).toContainText("Pets › Vet");
  await page.goto(`/g/${HOME}/expenses`);
  await expect(page.getByTestId("expense-row").filter({ hasText: "Vet visit" })).toContainText("Vet");
  await page.getByLabel("Add expense").click();
  await page.getByRole("button", { name: /Uncategorized › General|Pets › Vet/ }).click();
  await expect(page.getByRole("tab", { name: "Pets" })).toHaveCount(0);
});

test("test_partner_sees_the_household_category", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto("/settings/categories");
  await addPetsVet(page);
  await loginAs(page, "b@example.com");
  await page.goto("/settings/categories");
  await expect(page.getByRole("list", { name: "Categories", exact: true })).toContainText("Pets");
  await expect(page.getByRole("list", { name: "Categories", exact: true })).toContainText("Vet");
});
