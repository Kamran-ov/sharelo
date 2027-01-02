// Shared by the phone and desktop specs of ticket 096. Seed: `e2e_reset --with-meals` (backend/ledger/management/meals_seed.py)
// = the pantry of 094, and Alice may ask. Claude is the recorded answer of `backend/ai/e2e_fake.py`. Nothing leaves the machine.
import path from "node:path";

import { expect, type Browser, type Page } from "@playwright/test";

import { HOME, loginAs } from "./helpers";
import { openPantry, packs } from "./pantry";
import { line, type Layout } from "./shopping";
import { operator } from "./strangers";

const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const meal = (page: Page, title: string) => page.getByTestId("ideas").getByRole("article", { name: title, exact: true });
const titles = (page: Page) => page.getByTestId("ideas").getByRole("heading", { level: 4 });
const agree = (page: Page) => button(page, "I agree, ask for ideas").click();

async function openMeals(page: Page) {
  await openPantry(page);
  await button(page, "What can we cook?").click();
  await expect(page.getByTestId("ask-meals")).toBeVisible();
}
async function firstIdeas(page: Page) {
  await openMeals(page);
  await button(page, "Ask for ideas").click();
  await expect(page.getByTestId("ai-consent")).toContainText("Food rules can say something about health or beliefs.");
  await agree(page);
  await expect(titles(page)).toHaveText(["Pasta with spinach", "Rice with peas", "Butter pasta"]);
}

/** Ask, missing to the list, cooked, and the pantry is lower. Then the other person, who makes no call. */
export async function checkTheWholeMeal(page: Page, browser: Browser) {
  await firstIdeas(page);
  await expect(meal(page, "Pasta with spinach")).toContainText("Uses Spinach (estimate: about");
  await expect(page.getByTestId("ideas")).toContainText("Left out: 1 meal that needs more than that.");

  await button(page, "Up to 3 to buy").click();
  await button(page, "Ask for new ideas").click();
  await expect(titles(page)).toHaveCount(4);
  await expect(meal(page, "Pasta with cream")).toContainText("Missing: Cream (not at home)");
  await button(page, "Pasta with cream: put them on the list").click();
  await expect(meal(page, "Pasta with cream")).toContainText("On the list");

  await button(page, "Pasta with spinach: show steps").click();
  await expect(meal(page, "Pasta with spinach")).toContainText("Warm the spinach in a pan.");
  await button(page, "Pasta with spinach: we cooked this").click();
  await expect(page.getByLabel("Pasta, used of 1 kg")).toHaveValue("400");
  await page.getByLabel("Spinach, used of 250 g").fill("250");
  await page.getByRole("group", { name: "Parmesan" }).getByRole("button", { name: "Little left" }).click();
  await button(page, "Save").click();
  await expect(page.getByTestId("cooked-done")).toContainText("The pantry is up to date.");
  await button(page, "Done").click();
  // The same idea says now what is not there any more.
  await expect(meal(page, "Pasta with spinach")).toContainText("Missing: Spinach (not at home)");

  await openPantry(page);
  await expect(packs(page, "Spinach")).toHaveCount(0);
  await expect(packs(page, "Parmesan")).toContainText("little left");
  await expect(packs(page, "Pasta").filter({ hasText: "100 g" })).toHaveCount(1);
  await expect(packs(page, "Pasta").filter({ hasText: "500 g" })).toHaveCount(1);
  await page.goto(`/g/${HOME}/shopping`);
  await expect(line(page, "Cream, 200 ml")).toBeVisible();

  // Bea was not switched on: she sees the ideas, and nothing is asked.
  const other = await (await browser.newContext({ baseURL: new URL(page.url()).origin })).newPage();
  await loginAs(other, "b@example.com");
  await openPantry(other);
  await button(other, "What can we cook?").click();
  await expect(titles(other)).toHaveCount(4);
  await expect(other.getByTestId("ask-meals")).toHaveCount(0);
  await other.context().close();
  const boss = await operator(browser);
  await expect(boss.getByText(/AI this month \(UTC\)/)).toContainText("2 calls.");
  await boss.context().close();
}

/** Favourites without a call, and two planned meals that want the same pasta. */
export async function checkFavouritesAndPlan(page: Page) {
  await firstIdeas(page);
  await button(page, "Butter pasta: favourite").click();
  await expect(page.getByTestId("cook-now")).toContainText("Butter pasta");

  const ideas = page.getByTestId("ideas");
  await ideas.getByRole("button", { name: "Pasta with spinach: plan it" }).click();
  await ideas.getByRole("group", { name: "A day for Pasta with spinach" }).getByRole("button", { name: "Tomorrow" }).click();
  await expect(page.getByTestId("planned")).toHaveCount(1);
  // 400 of 1,000 g are promised, and 700 are needed.
  await expect(page.getByTestId("cook-now")).toHaveCount(0);
  await expect(page.getByTestId("other-favourites")).toContainText("Pasta (kept for Pasta with spinach)");
  await expect(page.getByTestId("ask-meals")).toContainText("Kept for your plan: Parmesan, Pasta (400 g), Spinach (200 g)");

  await ideas.getByRole("button", { name: "Butter pasta: plan it" }).click();
  await ideas.getByRole("group", { name: "A day for Butter pasta" }).getByRole("button", { name: "Today" }).click();
  // The earlier day has it, whichever was planned first.
  await expect(page.getByTestId("planned")).toHaveCount(2);
  await expect(page.getByTestId("planned").nth(0)).toContainText("Butter pasta");
  await expect(page.getByTestId("planned").nth(0)).toContainText("Everything is at home");
  await expect(page.getByTestId("planned").nth(1)).toContainText("Pasta (kept for Butter pasta)");

  await page.reload();
  await expect(page.getByTestId("planned")).toHaveCount(2);
  await button(page, "Butter pasta: take it off the plan").click();
  await expect(page.getByTestId("planned")).toHaveCount(1);
}

/** "Never use" removes a meal, and the page says that it is no guarantee. */
export async function checkFoodRules(page: Page) {
  await openMeals(page);
  await button(page, "Food rules and basics").click();
  await expect(page.getByTestId("food-rules")).toContainText("This is a help and not a guarantee for allergies. Always check the label.");
  await page.getByLabel("Add to “Never use”").fill("SPINACH");
  await page.getByLabel("Add to “Never use”").press("Enter");
  await expect(button(page, "Remove SPINACH from “Never use”")).toBeVisible();
  await page.getByRole("dialog").or(page.getByRole("complementary", { name: "Food rules and basics" })).getByRole("button", { name: "Close", exact: true }).first().click();
  await button(page, "Ask for ideas").click();
  await agree(page);
  await expect(titles(page)).toHaveText(["Rice with peas", "Butter pasta"]);
  await expect(page.getByTestId("ideas")).toContainText("1 meal with SPINACH");
}

const picture = async (page: Page, name: string) => {
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.screenshot({ path: path.resolve(process.cwd(), `../docs/screenshots/096/${name}-${scheme}.png`), animations: "disabled" });
  }
  await page.emulateMedia({ colorScheme: "light" });
};

export async function mealShots(page: Page, layout: Layout) {
  await openMeals(page);
  await picture(page, `${layout}-choices`);
  await button(page, "Ask for ideas").click();
  await expect(page.getByTestId("ai-consent")).toBeVisible();
  await picture(page, `${layout}-consent`);
  await agree(page);
  await expect(titles(page)).toHaveCount(3);
  await page.getByTestId("ideas").evaluate((el) => el.scrollIntoView());
  await picture(page, `${layout}-results`);
  await button(page, "Pasta with spinach: show steps").click();
  await picture(page, `${layout}-steps`);
  await button(page, "Pasta with spinach: we cooked this").click();
  await expect(page.getByLabel("Pasta, used of 1 kg")).toBeVisible();
  await picture(page, `${layout}-cooked`);
  await page.keyboard.press("Escape");

  const ideas = page.getByTestId("ideas");
  for (const [title, when] of [
    ["Pasta with spinach", "Today"],
    ["Butter pasta", "Tomorrow"],
  ]) {
    await ideas.getByRole("button", { name: `${title}: plan it` }).click();
    await ideas.getByRole("group", { name: `A day for ${title}` }).getByRole("button", { name: when }).click();
    await expect(page.getByTestId("planned").filter({ hasText: title }).first()).toBeVisible();
  }
  await expect(page.getByTestId("planned")).toHaveCount(2);
  await page.getByTestId("plan").evaluate((el) => el.scrollIntoView());
  await picture(page, `${layout}-plan`);

  await button(page, "Breakfast").click();
  await button(page, "Ask for new ideas").click();
  await expect(page.getByTestId("not-enough")).toHaveText("There is not enough at home.");
  await expect(page.getByTestId("nearest")).toContainText("Pancakes");
  await ideas.evaluate((el) => el.scrollIntoView());
  await picture(page, `${layout}-not-enough`);

  await button(page, "Food rules and basics").click();
  await expect(page.getByTestId("food-rules")).toBeVisible();
  await picture(page, `${layout}-rules`);
}
