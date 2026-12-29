import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { ALICE, apiCall, categoryId, expectNoHorizontalScroll, generalCategoryId, HOME, loginAsFixtureUser, openExpenses, resetFixture, seedExpense, today } from "./helpers";
import { BEA, countTaps, joinRome, net, rows, seedMercato, shots, slowSaves, undo } from "./quickAdd";

// Ticket 069: adding an expense in seconds, on the phone. No screenshot counts pixels here; the
// pictures for the report are taken by the last tests.
test.beforeEach(() => resetFixture());

const form = (page: Page) => page.getByRole("dialog", { name: "New expense" });
const row = (page: Page, text: string) => page.getByTestId("expense-row").filter({ hasText: text });
const save = (page: Page) => form(page).getByRole("button", { name: "Save", exact: true });

async function openForm(page: Page) {
  await page.getByLabel("Add expense").click();
  await expect(form(page).getByLabel("In one line")).toBeFocused();
}

// KEY 1
test("test_usual_expense_takes_at_most_3_taps", async ({ page }) => {
  const taps = await countTaps(page);
  await loginAsFixtureUser(page);
  await seedMercato(page);
  await page.goto("/groups");
  await expect(page.getByRole("link", { name: /Home/ }).first()).toBeVisible();
  const before = taps();

  await page.getByRole("link", { name: /Home/ }).first().click();
  await page.getByLabel("Add expense").click();
  // Typed, not filled in: this fails when the cursor is not in the line.
  await page.keyboard.type("12.50 mercato");
  await expect(form(page).getByLabel("In one line")).toHaveValue("12.50 mercato");
  await expect(form(page).getByTestId("from-last-time")).toHaveText("Category and split from last time.");
  await save(page).click();
  await expect(row(page, "mercato").first()).toContainText("12.50");
  await expect(page.getByRole("button", { name: "Undo" })).toBeVisible();

  const used = taps() - before;
  expect(used).toBeLessThanOrEqual(3);
  expect(used, "group, Add, Save: the counter misses none and invents none").toBe(3);
  const saved = (await rows(page)).find((r) => r.description === "mercato")!;
  expect(saved).toMatchObject({ amount_cents: 1250, category: await categoryId(page, "Groceries"), date: today(), payers: [{ member: ALICE, paid_cents: 1250 }] });
  expect(Object.fromEntries(saved.splits.map((s) => [s.member, s.owed_cents]))).toEqual({ [ALICE]: 875, [BEA]: 375 });
});

// The control for KEY 1: the 875/375 in Groceries there can only come from last time.
test("test_the_same_typing_without_a_last_time_saves_the_start_values", async ({ page }) => {
  await openExpenses(page);
  await openForm(page);
  await page.keyboard.type("12.50 mercato");
  await save(page).click();
  await expect(row(page, "mercato")).toContainText("12.50");
  const [saved] = await rows(page);
  expect(saved.category).toBe(await generalCategoryId(page));
  expect(Object.fromEntries(saved.splits.map((s) => [s.member, s.owed_cents]))).toEqual({ [ALICE]: 625, [BEA]: 625 });
});

test("test_undo_removes_the_expense_and_restores_balances", async ({ page }) => {
  await openExpenses(page);
  await seedExpense(page, { description: "Before", amount_cents: 3000 });
  const start = await net(page);
  await openForm(page);
  await page.keyboard.type("10 first");
  await form(page).getByRole("button", { name: "Save and add another" }).click();
  await expect(form(page).getByRole("status").filter({ hasText: "Saved first" })).toBeVisible();
  expect(await net(page)).not.toEqual(start);
  await expect(form(page).getByRole("button", { name: "Undo" })).toBeVisible();
  await undo(page);
  expect(await net(page)).toEqual(start);

  await page.keyboard.press("Escape");
  await openForm(page);
  await page.keyboard.type("20 second");
  await save(page).click();
  await expect(row(page, "second")).toContainText("you lent 10.00");
  await undo(page);
  await expect(row(page, "second")).toHaveCount(0);
  expect(await net(page)).toEqual(start);
  expect((await rows(page)).map((r) => r.description)).toEqual(["Before"]);
});

for (const how of ["taps", "Enter"] as const) {
  test(`test_double_${how}_on_save_makes_one_expense`, async ({ page }) => {
    await openExpenses(page);
    const sent = await slowSaves(page, 700);
    await openForm(page);
    await page.keyboard.type("12.50 mercato");
    if (how === "taps") {
      const at = (await save(page).boundingBox())!;
      const [x, y] = [at.x + at.width / 2, at.y + at.height / 2];
      await page.mouse.click(x, y);
      await page.mouse.click(x, y);
    } else {
      await page.keyboard.press("Enter");
      await page.keyboard.press("Enter");
    }
    await expect(page.getByRole("button", { name: "Undo" })).toBeVisible();
    expect(sent()).toBe(1);
    expect((await rows(page)).filter((r) => r.description === "mercato")).toHaveLength(1);
  });

  test(`test_double_${how}_on_add_another_makes_one_expense`, async ({ page }) => {
    await openExpenses(page);
    const sent = await slowSaves(page, 700);
    await openForm(page);
    await page.keyboard.type("12.50 mercato");
    const another = form(page).getByRole("button", { name: "Save and add another" });
    if (how === "taps") {
      await another.dblclick();
    } else {
      await another.focus();
      await page.keyboard.press("Enter");
      await page.keyboard.press("Enter");
    }
    await expect(form(page).getByRole("button", { name: "Undo" })).toBeVisible();
    await expect(form(page).getByLabel("In one line")).toHaveValue("");
    expect(sent()).toBe(1);
    expect(await rows(page)).toHaveLength(1);
  });
}

test("test_undo_answers_while_other_taps_are_ignored", async ({ page }) => {
  await openExpenses(page);
  // An instant answer, so that Undo is there while the tap shield still is.
  await page.route("**/api/groups/*/expenses/", (route) =>
    route.request().method() === "POST" ? route.fulfill({ status: 201, json: { id: 987654, description: "mercato" } }) : route.continue(),
  );
  await openForm(page);
  await page.keyboard.type("12.50 mercato");
  // Every frame: what would a tap on Undo, and on the navigation, hit while the shield is up?
  await page.evaluate(() => {
    const hit = (el: Element) => {
      const r = el.getBoundingClientRect();
      const top = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
      return top !== null && (el === top || el.contains(top));
    };
    const seen: { undo: boolean; nav: boolean }[] = ((window as unknown as { seen: unknown }).seen = []) as never;
    const look = () => {
      const undo = [...document.querySelectorAll("button")].find((b) => b.textContent === "Undo");
      const nav = document.querySelector("nav a");
      if (undo && nav && document.querySelector("[data-testid=tap-shield]")) seen.push({ undo: hit(undo), nav: hit(nav) });
      requestAnimationFrame(look);
    };
    look();
  });
  await save(page).click();
  // 087: the form closes and the shield goes up once the expense is stored, so "no shield" right after the tap says nothing.
  await expect(page.getByRole("button", { name: "Undo" })).toBeVisible();
  await expect(page.getByTestId("tap-shield")).toHaveCount(0);
  const seen = await page.evaluate(() => (window as unknown as { seen: { undo: boolean; nav: boolean }[] }).seen);
  expect(seen.length).toBeGreaterThan(0);
  expect(seen.every((s) => s.undo && !s.nav)).toBe(true);
});

test("test_the_five_buttons_change_the_balances_as_they_say", async ({ page }) => {
  await openExpenses(page);
  await openForm(page);
  // Alice's net after 10.00 with each button.
  const cases: [string, number][] = [
    ["Split equally", 500],
    ["Only me", 0],
    ["Only Bea", 0],
    ["I paid all for Bea", 1000],
    ["Bea paid, split", -500],
  ];
  let sum = 0;
  for (const [i, [label, change]] of cases.entries()) {
    await form(page).getByLabel("In one line").fill(`10 thing ${"abcde"[i]}`);
    await form(page).getByRole("button", { name: label, exact: true }).click();
    await form(page).getByRole("button", { name: "Save and add another" }).click();
    await expect(form(page).getByLabel("In one line")).toHaveValue("");
    sum += change;
    expect((await net(page))[ALICE] ?? 0, label).toBe(sum);
  }
});

test("test_add_again_makes_a_second_expense_for_today", async ({ page }) => {
  await openExpenses(page);
  await seedExpense(page, { description: "Rent", amount_cents: 90000, date: "2026-01-05", preset: "percentage", params: { percent_payer: 70 } });
  await page.reload();
  await row(page, "Rent").getByRole("button").click();
  await page.getByRole("button", { name: "Add again" }).click();
  await expect(form(page).getByLabel("Date")).toHaveValue(today());
  await save(page).click();
  await expect(row(page, "Rent")).toHaveCount(2);
  const [a, b] = await rows(page);
  expect([a.date, b.date]).toEqual([today(), "2026-01-05"]);
  expect(a.splits).toEqual(b.splits);
});

// ---- the home-screen shortcut ----

test("test_shortcut_opens_the_form_in_the_last_group_once", async ({ page }) => {
  await loginAsFixtureUser(page);
  const { id } = await joinRome(page);
  await page.goto(`/g/${id}/balances`);
  await expect(page.getByRole("heading", { name: "Rome trip" })).toBeVisible();
  await page.goto("/add");
  await expect(form(page)).toBeVisible();
  await expect(page).toHaveURL(new RegExp(`/g/${id}/expenses$`));
  await page.reload();
  await expect(page.getByLabel("Add expense")).toBeEnabled();
  await expect(form(page)).toHaveCount(0);
});

test("test_shortcut_with_a_group_left_since_uses_the_main_one", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.evaluate(() => localStorage.setItem("sharelo.lastGroup", "987654"));
  await page.goto("/add");
  await expect(form(page)).toBeVisible();
  await expect(page).toHaveURL(new RegExp(`/g/${HOME}/expenses$`));
});

test("test_shortcut_signed_out_goes_on_after_sign_in", async ({ page }) => {
  await page.goto("/add");
  await expect(page).toHaveURL(/\/login$/);
  await page.getByLabel("Email").fill("a@example.com");
  await page.getByLabel("Password").fill("password1234");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(form(page)).toBeVisible();
  await expect(page).toHaveURL(new RegExp(`/g/${HOME}/expenses$`));
});

// ---- 390 px and the pictures ----

test("test_form_with_long_names_has_no_sideways_scroll", async ({ page }) => {
  resetFixture("--with-long-text");
  await loginAsFixtureUser(page);
  const groups = (await apiCall(page, "GET", "/groups/")) as { id: number }[];
  for (const { id } of groups) {
    await page.goto(`/g/${id}/expenses`);
    await openForm(page);
    await expectNoHorizontalScroll(page);
    await page.keyboard.type(`12.50 ${"Supercalifragilistic".repeat(6)}`);
    await form(page).getByText("More", { exact: true }).click();
    await expectNoHorizontalScroll(page);
  }
});

test("test_pictures_of_the_phone_form", async ({ page }) => {
  await openExpenses(page);
  await seedMercato(page);
  await page.reload();
  await openForm(page);
  await page.keyboard.type("12.50 merc");
  await expect(form(page).getByRole("group", { name: "Used before" })).toBeVisible();
  await shots(page, "phone-line-and-chips");
  await form(page).getByLabel("In one line").fill("12.50 mercato yesterday");
  await expect(form(page).getByTestId("from-last-time")).toBeVisible();
  await shots(page, "phone-from-last-time");
  await form(page).getByLabel("In one line").fill("7 days pass 20");
  await expect(form(page).getByText("Which is the amount?")).toBeVisible();
  await shots(page, "phone-which-amount");
  await form(page).getByRole("button", { name: "20.00" }).click();
  await form(page).getByRole("button", { name: "Bea paid, split" }).click();
  await form(page).getByText("More", { exact: true }).click();
  await form(page).getByRole("group", { name: "Split mode" }).scrollIntoViewIfNeeded();
  await shots(page, "phone-more");
  await form(page).getByRole("button", { name: "Save and add another" }).click();
  await expect(form(page).getByRole("button", { name: "Undo" })).toBeVisible();
  await form(page).getByRole("button", { name: "Undo" }).scrollIntoViewIfNeeded();
  await shots(page, "phone-undo-in-form");
  const { id } = await joinRome(page);
  await page.goto(`/g/${id}/expenses`);
  await openForm(page);
  await shots(page, "phone-three-people");
});
