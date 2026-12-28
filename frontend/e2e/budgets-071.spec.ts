import path from "node:path";

import type { Locator, Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { categoryId, expectNoHorizontalScroll, HOME, homeScope, loginAs, resetFixture, seedExpense } from "./helpers";

// Ticket 071: personal and yearly budgets, carry over, sharing, the same figures on both layouts.
// `--with-budgets`: Groceries 400.00 for the whole group, +50.00 carried from last month.
// Alice is profile a@example.com, Bea b@example.com; a "half" expense counts whole for the group.
test.beforeEach(({ page }) => homeScope(page));
test.beforeEach(() => resetFixture("--with-budgets"));

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/071");
const PHONE = { width: 390, height: 844 };
const DESKTOP = { width: 1440, height: 900 };

/** One screen with `at` in its middle: on a full-page picture the phone's bottom bar hides rows. */
async function snap(page: Page, name: string, at: Locator) {
  await at.evaluate((el) => el.scrollIntoView({ block: "center" }));
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await page.screenshot({ path: path.join(SHOTS, `${name}-${mode}.png`) });
  }
  await page.emulateMedia({ colorScheme: "light" });
}

type Draft = { category: string; amount: string; mine?: boolean; yearly?: boolean; carry?: boolean };

async function addBudget(page: Page, d: Draft) {
  await page.goto(`/g/${HOME}/settings`);
  await page.getByRole("button", { name: "Add budget" }).click();
  const form = page.getByRole("form", { name: "New budget" });
  await form.getByLabel("Budget category").selectOption({ label: d.category });
  if (d.mine) await form.getByLabel("For", { exact: true }).selectOption("me");
  if (d.yearly) await form.getByLabel("Period").selectOption("yearly");
  await form.getByLabel(d.yearly ? "Yearly limit" : "Monthly limit").fill(d.amount);
  if (d.carry) await form.getByLabel(/^Carry over/).check();
  await form.getByRole("button", { name: "Save" }).click();
  await expect(form).toHaveCount(0);
}

/** Alice: 312.80 of Groceries and 100.00 of Dining out today, half each; one group budget from the
 *  fixture, two of her own. */
async function start(page: Page) {
  await loginAs(page, "a@example.com");
  await seedExpense(page, { description: "Market", amount_cents: 31280, category: await categoryId(page, "Groceries") });
  await seedExpense(page, { description: "Pizza", amount_cents: 10000, category: await categoryId(page, "Dining out") });
  await addBudget(page, { category: "Groceries", amount: "150", mine: true, carry: true });
  await addBudget(page, { category: "Dining out", amount: "600", mine: true, yearly: true });
}

/** Every budget row of the page as text, with the bar's own words. */
async function rows(page: Page): Promise<string[]> {
  await expect(page.getByTestId("budget-row").first()).toBeVisible();
  return page.getByTestId("budget-row").evaluateAll((els) =>
    els.map((el) => [...el.querySelectorAll("div > span, div > b, p"), el.querySelector("[role=img]")!].map((n) => n.getAttribute("aria-label") ?? n.textContent).join(" | ")),
  );
}

test("test_phone_and_desktop_show_the_same_budgets", async ({ page }) => {
  await start(page);
  const seen: Record<string, string[]> = {};
  for (const [who, query] of [
    ["everyone", ""],
    ["alice", "&person=1"],
  ] as const) {
    for (const view of ["month", "year"] as const) {
      if (who === "everyone" && view === "year") continue; // the group has no yearly budget
      await page.setViewportSize(PHONE);
      await page.goto(`/g/${HOME}/insights?scope=home&view=${view}${query}`);
      const phone = await rows(page);
      if (view === "month") await expectNoHorizontalScroll(page);
      if (view === "month") await snap(page, `phone-insights-${who}`, page.locator("#insights-budgets"));
      await page.setViewportSize(DESKTOP);
      await expect(page.getByTestId("desktop-insights")).toBeVisible();
      expect(await rows(page), `${who} ${view}`).toEqual(phone);
      if (view === "month") await snap(page, `desktop-insights-${who}`, page.locator("#insights-budgets"));
      seen[`${who} ${view}`] = phone;
    }
  }
  // The same is not enough: these are the right figures.
  expect(seen["everyone month"]).toHaveLength(1);
  expect(seen["everyone month"][0]).toContain("312.80 / 450.00");
  expect(seen["everyone month"][0]).toMatch(/Limit 400\.00 · \+50\.00 carried from [A-Z][a-z]+/);
  expect(seen["alice month"]).toHaveLength(2);
  expect(seen["alice month"].join()).toContain("156.40 / 150.00");
  expect(seen["alice month"].join()).toContain("over by 6.40");
  expect(seen["alice year"]).toHaveLength(1);
  expect(seen["alice year"][0]).toContain("50.00 / 600.00");
  expect(seen["alice year"][0]).toMatch(/\d+% of the year has passed/);
});

test("test_everyone_leads_to_my_own_budgets", async ({ page }) => {
  await start(page);
  await page.goto(`/g/${HOME}/insights?scope=home&view=month`);
  await page.getByRole("button", { name: "Your own budgets: 2, 1 over" }).click();
  await expect(page).toHaveURL(/person=1/);
  await expect(page.getByRole("region", { name: "Alice’s budgets" }).getByTestId("budget-row")).toHaveCount(2);
});

test("test_my_budget_is_private_until_i_share_it", async ({ page }) => {
  await start(page);
  await snap(page, "phone-settings", page.getByRole("region", { name: "Budgets" }));
  await page.getByRole("button", { name: "Add budget" }).click();
  const form = page.getByRole("form", { name: "New budget" });
  await form.getByLabel("For", { exact: true }).selectOption("me");
  await snap(page, "phone-form", form);

  await loginAs(page, "b@example.com");
  await page.goto(`/g/${HOME}/settings`);
  await expect(page.getByTestId("budget")).toHaveCount(1); // the whole group's
  await page.goto(`/g/${HOME}/insights?scope=home&view=month&person=1`);
  await expect(page.getByTestId("budgets-none")).toHaveText(/No budgets to show for Alice\./);

  await loginAs(page, "a@example.com");
  await page.goto(`/g/${HOME}/settings`);
  await page.getByTestId("budget").filter({ hasText: "150.00" }).getByRole("button", { name: "Edit" }).click();
  await page.getByLabel(/can see it$/).check();
  await page.getByRole("form", { name: /^Edit budget/ }).getByRole("button", { name: "Save" }).click();
  await expect(page.getByTestId("budget").filter({ hasText: "150.00" })).toContainText("others can see it");

  await loginAs(page, "b@example.com");
  await page.goto(`/g/${HOME}/settings`);
  const shared = page.getByTestId("budget").filter({ hasText: "150.00" });
  await expect(shared).toContainText("Alice");
  await expect(shared.getByRole("button")).toHaveCount(0);
  await expect(page.getByTestId("budget")).toHaveCount(2); // the yearly one is still Alice's alone
  await page.goto(`/g/${HOME}/insights?scope=home&view=month&person=1`);
  await expect(page.getByRole("region", { name: "Alice’s budgets" }).getByTestId("budget-row")).toHaveCount(1);
});

test("test_desktop_settings_add_change_and_suggest", async ({ page }) => {
  await loginAs(page, "a@example.com");
  await page.setViewportSize(DESKTOP);
  await page.goto(`/g/${HOME}/settings?section=budgets`);
  const form = page.getByRole("form", { name: "New budget" });
  await form.getByLabel("Budget category").selectOption({ label: "Groceries" });
  await form.getByRole("button", { name: "Suggest a limit" }).click();
  // The fixture began last month, so no month is full yet.
  await expect(form.getByTestId("budget-suggestion")).toHaveText("Not enough full months yet.");
  await form.getByLabel("For", { exact: true }).selectOption("me");
  await form.getByLabel("Monthly limit").fill("150");
  await form.getByRole("button", { name: "Add budget" }).click();
  const mine = page.getByRole("table", { name: "Yours" });
  await expect(mine.getByTestId("budget-limit")).toHaveText("150.00");
  await mine.getByLabel(/^Carry over:/).check();
  await mine.getByLabel(/^Others see it:/).check();
  await page.reload();
  await expect(mine.getByLabel(/^Carry over:/)).toBeChecked();
  await expect(mine.getByLabel(/^Others see it:/)).toBeChecked();
  await snap(page, "desktop-settings", mine);
});

test("test_a_yearly_budget_opens_the_expenses_of_its_year", async ({ page }) => {
  await start(page);
  await page.setViewportSize(DESKTOP);
  await page.goto(`/g/${HOME}/insights?scope=home&view=month&person=1`);
  await page.getByTestId("budgets-yearly").getByRole("link", { name: "Show expenses" }).click();
  await expect(page).toHaveURL(/from=\d{4}-01-01&to=\d{4}-12-31/);
  await expect(page.getByRole("table", { name: "Expenses" })).toContainText("Pizza");
  await expect(page.getByRole("table", { name: "Expenses" })).not.toContainText("Market");
});
