import type { Page, TestInfo } from "@playwright/test";

import { expect, test } from "./fixtures";
import { apiCall, HOME, loginAsFixtureUser, resetFixture, seedExpense, shot } from "./helpers";

// Ticket 058 (desktop, 1440×900): Settings → Categories as an app section; "Pets › Vet" is
// offered in the expenses bulk set; the merge dialog names the count.
test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(() => resetFixture());

type Node = { id: number; name: string; own: boolean; children: Node[] };

async function both(page: Page, info: TestInfo, name: string) {
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await shot(page, info, "058", `-${name}-desktop-${mode}`);
  }
  await page.emulateMedia({ colorScheme: "light" });
}

async function idOf(page: Page, name: string): Promise<number> {
  const tree = (await apiCall(page, "GET", "/categories/")) as Node[];
  // Own ones first: the default tree has a "Home › Pets" too.
  const all = tree.flatMap((p) => [p, ...p.children]);
  return (all.find((n) => n.name === name && n.own) ?? all.find((n) => n.name === name))!.id;
}

test("test_desktop_categories_section_bulk_set_and_merge_dialog", async ({ page }, testInfo) => {
  await loginAsFixtureUser(page);
  await page.goto("/settings?section=categories");
  await page.getByTestId("category-add").click();
  await page.getByTestId("category-name").fill("Pets");
  await page.getByTestId("category-save").click();
  await expect(page.getByTestId("category-form")).toHaveCount(0);
  await page.getByTestId(`category-add-child-${await idOf(page, "Pets")}`).click();
  await page.getByTestId("category-name").fill("Vet");
  await page.getByTestId("category-save").click();
  await expect(page.getByTestId("category-form")).toHaveCount(0);
  const vet = await idOf(page, "Vet");
  await expect(page.getByTestId(`category-row-${vet}`)).toBeVisible();
  await both(page, testInfo, "categories");

  const seeded = (await seedExpense(page, { description: "Kibble" })) as { id: number };
  await page.goto(`/g/${HOME}/expenses`);
  await page.getByLabel(/^Select .*Kibble/).check();
  const bar = page.getByRole("region", { name: "Selection" });
  const combo = bar.getByRole("combobox", { name: "Change category" });
  await combo.fill("Vet");
  await page.getByRole("option", { name: "Pets › Vet" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Change category" }).click();
  await expect(page.getByRole("alertdialog")).toHaveCount(0);
  const rows = (await apiCall(page, "GET", `/groups/${HOME}/expenses/`)) as { results: { id: number; category: number }[] };
  expect(rows.results.find((r) => r.id === seeded.id)!.category).toBe(vet);

  await page.goto("/settings?section=categories");
  await page.getByTestId(`category-merge-${vet}`).click();
  const dialog = page.getByRole("alertdialog");
  await dialog.getByTestId("merge-target").selectOption({ label: "Food and drink › Groceries" });
  await expect(dialog.getByTestId("merge-summary")).toContainText("Move 1 expense from Pets › Vet to Food and drink › Groceries?");
  await both(page, testInfo, "merge-dialog");
  await dialog.getByRole("button", { name: "Move 1" }).click();
  await expect(page.getByTestId("categories-archived")).toContainText("Pets › Vet");
  const after = (await apiCall(page, "GET", `/groups/${HOME}/expenses/`)) as { results: { id: number; category: number }[] };
  expect(after.results.find((r) => r.id === seeded.id)!.category).toBe(await idOf(page, "Groceries"));
});
