import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { ALICE, HOME, loginAsFixtureUser, resetFixture, seedExpense, today } from "./helpers";
import { BEA, joinRome, net, rows, seedMercato, shots, slowSaves, undo } from "./quickAdd";

// Ticket 069 in the desktop panel.
test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(() => resetFixture());

const panel = (page: Page) => page.getByRole("dialog", { name: "Add expense" });

async function open(page: Page, seed?: () => Promise<unknown>) {
  await loginAsFixtureUser(page);
  await seed?.();
  await page.goto(`/g/${HOME}/expenses`);
  await expect(page.getByRole("table", { name: "Expenses" })).toBeVisible();
  await page.keyboard.press("n");
  await expect(panel(page).getByLabel("In one line")).toBeFocused();
}

test("test_one_line_and_ctrl_enter_save_with_last_times_split", async ({ page }) => {
  await open(page, () => seedMercato(page));
  await page.keyboard.type("12.50 mercato");
  await expect(panel(page).getByTestId("from-last-time")).toBeVisible();
  await page.keyboard.press("Control+Enter");
  await expect(panel(page)).toHaveCount(0);
  await expect(page.getByRole("status").filter({ hasText: "Saved mercato" })).toBeVisible();
  const saved = (await rows(page)).find((r) => r.description === "mercato")!;
  expect(Object.fromEntries(saved.splits.map((s) => [s.member, s.owed_cents]))).toEqual({ [ALICE]: 875, [BEA]: 375 });
});

for (const how of ["clicks", "Ctrl+Enter"] as const) {
  test(`test_double_${how}_on_save_makes_one_expense_desktop`, async ({ page }) => {
    await open(page);
    const sent = await slowSaves(page, 700);
    await page.keyboard.type("12.50 mercato");
    if (how === "clicks") {
      const at = (await panel(page).getByRole("button", { name: "Save", exact: true }).boundingBox())!;
      await page.mouse.dblclick(at.x + at.width / 2, at.y + at.height / 2);
    } else {
      await page.keyboard.press("Control+Enter");
      await page.keyboard.press("Control+Enter");
    }
    await expect(page.getByRole("button", { name: "Undo" })).toBeVisible();
    expect(sent()).toBe(1);
    expect(await rows(page)).toHaveLength(1);
  });
}

test("test_undo_in_the_open_panel_restores_balances", async ({ page }) => {
  await open(page);
  const start = await net(page);
  await page.keyboard.type("10 first");
  await panel(page).getByRole("button", { name: "Save and add another" }).click();
  await expect(panel(page).getByRole("button", { name: "Undo" })).toBeVisible();
  await expect(panel(page).getByLabel("In one line")).toBeFocused();
  await undo(page);
  expect(await net(page)).toEqual(start);
  await expect(panel(page)).toBeVisible();
  expect(await rows(page)).toEqual([]);
});

test("test_add_again_from_a_trip_row_in_home_adds_to_the_trip", async ({ page }) => {
  await loginAsFixtureUser(page);
  const { id, byName } = await joinRome(page);
  await seedExpense(page, { description: "Local", amount_cents: 100 });
  const names = Object.keys(byName);
  await page.goto(`/g/${id}/expenses`);
  await expect(page.getByRole("table", { name: "Expenses" })).toBeVisible();
  await page.keyboard.press("n");
  await expect(panel(page).getByLabel("In one line")).toBeFocused();
  await page.keyboard.type("30 gelato");
  await page.keyboard.press("Control+Enter");
  await expect(page.getByRole("status").filter({ hasText: "Saved gelato" })).toBeVisible();
  await page.goto(`/g/${HOME}/expenses?home=1`);
  await page.getByRole("row", { name: /^gelato,/ }).click();
  await page.getByRole("dialog", { name: "Edit expense" }).getByRole("button", { name: "Add again" }).click();
  await expect(panel(page).getByLabel("Description")).toHaveValue("gelato");
  await expect(panel(page).getByLabel("Date")).toHaveValue(today());
  await panel(page).getByRole("button", { name: "Save", exact: true }).click();
  await expect(panel(page)).toHaveCount(0);
  expect((await rows(page, id)).filter((r) => r.description === "gelato")).toHaveLength(2);
  expect((await rows(page)).map((r) => r.description)).toEqual(["Local"]);
  expect(names.length).toBeGreaterThan(2);
});

test("test_shortcut_opens_the_desktop_panel", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto("/add");
  await expect(panel(page)).toBeVisible();
  await expect(page).toHaveURL(new RegExp(`/g/${HOME}/expenses$`));
  await page.reload();
  await expect(page.getByRole("table", { name: "Expenses" })).toBeVisible();
  await expect(panel(page)).toHaveCount(0);
});

test("test_pictures_of_the_desktop_panel", async ({ page }) => {
  await open(page, () => seedMercato(page));
  await page.keyboard.type("12.50 mercato yesterday");
  await expect(panel(page).getByTestId("from-last-time")).toBeVisible();
  await shots(page, "desktop-from-last-time");
  await panel(page).getByLabel("In one line").fill("7 days pass 20");
  await expect(panel(page).getByText("Which is the amount?")).toBeVisible();
  await shots(page, "desktop-which-amount");
  await panel(page).getByRole("button", { name: "20.00" }).click();
  await panel(page).getByRole("button", { name: "Save and add another" }).click();
  await expect(panel(page).getByRole("button", { name: "Undo" })).toBeVisible();
  await shots(page, "desktop-undo-in-panel");
  const { id } = await joinRome(page);
  await page.goto(`/g/${id}/expenses`);
  await expect(page.getByRole("table", { name: "Expenses" })).toBeVisible();
  await page.keyboard.press("n");
  await expect(panel(page).getByLabel("In one line")).toBeFocused();
  await shots(page, "desktop-three-people");
});
