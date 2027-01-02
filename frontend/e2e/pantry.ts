// Shared by the phone and desktop specs of ticket 094. Seed: `e2e_reset --with-pantry`
// (backend/ledger/management/pantry_seed.py). Its days are counted from today, and so are the ones here,
// so that the specs give the same result on every date.
import path from "node:path";

import { expect, type Browser, type Page } from "@playwright/test";

import { HOME, loginAs } from "./helpers";
import { addProduct, basket, line, openPart, type Layout } from "./shopping";

export const inPlace = (page: Page, place: string) => page.getByRole("region", { name: place, exact: true });
export const packs = (page: Page, name: string) => page.getByTestId("pantry-line").filter({ hasText: name });
export const quick = (page: Page, name: string, what: string) => page.getByRole("button", { name: `${name}: ${what}`, exact: true });

export async function openPantry(page: Page) {
  await page.goto(`/g/${HOME}/pantry`);
  await expect(page.getByTestId("pantry")).toBeVisible();
}
export async function toPantry(page: Page, layout: Layout) {
  await page.getByRole(layout === "phone" ? "button" : "link", { name: layout === "phone" ? "At home" : "Pantry" }).click();
  await expect(page.getByTestId("pantry")).toBeVisible();
}
export async function toList(page: Page, layout: Layout) {
  await page.getByRole(layout === "phone" ? "button" : "link", { name: layout === "phone" ? "To buy" : "Shopping" }).click();
  await expect(page.getByTestId("shopping-open")).toBeVisible();
}

/** List, shop, finish, pantry, used up, back on the list, and bought again. Starts with an empty list and pantry. */
export async function checkTheWholeRound(page: Page, layout: Layout) {
  await page.goto(`/g/${HOME}/shopping`);
  await addProduct(page, "milk 1 l");
  await addProduct(page, "candle wax");
  await line(page, "milk, 1 l").click();
  await line(page, "candle wax").click();
  await expect(basket(page).getByRole("checkbox")).toHaveCount(2);

  // One correction and one "not food".
  await page.getByRole("button", { name: "Finish shopping" }).click();
  await page.getByRole("button", { name: "Correct milk" }).click();
  await page.getByLabel("Amount").fill("2");
  await page.getByRole("button", { name: "Correct candle wax" }).click();
  await page.getByRole("button", { name: "Not food", exact: true }).click();
  await expect(page.getByTestId("finish-not-food")).toContainText("candle wax");
  await page.getByRole("button", { name: "Finish", exact: true }).click();
  await expect(openPart(page)).toContainText("Nothing to buy");

  await toPantry(page, layout);
  await expect(page.getByTestId("pantry-line")).toHaveCount(1);
  await expect(inPlace(page, "Fridge")).toContainText("milk");
  await expect(inPlace(page, "Fridge")).toContainText("2 l");
  await expect(inPlace(page, "Fridge")).toContainText("Estimate: about");

  await quick(page, "milk", "used up").click();
  await page.getByRole("button", { name: "Put on the list" }).click();
  await expect(page.getByTestId("pantry-line")).toHaveCount(0);

  await toList(page, layout);
  await expect(line(page, "milk")).toBeVisible();

  // The next time nobody is asked about the wax again.
  await addProduct(page, "candle wax");
  await line(page, "milk").click();
  await line(page, "candle wax").click();
  await expect(basket(page).getByRole("checkbox")).toHaveCount(2);
  await page.getByRole("button", { name: "Finish shopping" }).click();
  await expect(page.getByTestId("finish-not-food")).toContainText("candle wax");
  await expect(page.getByTestId("finish-line")).toHaveCount(1);
  await page.getByRole("button", { name: "Finish", exact: true }).click();
  await toPantry(page, layout);
  await expect(page.getByTestId("pantry-line")).toHaveCount(1);
  await page.reload();
  await expect(page.getByTestId("pantry-line")).toHaveCount(1);
}

const SOON = { timeout: 10_000 };

/** Alice's and Bea's browsers in one pantry, without a reload. */
export async function checkTwoPantries(browser: Browser, alice: Page, viewport: { width: number; height: number }) {
  const context = await browser.newContext({ viewport, baseURL: new URL(alice.url()).origin });
  const bea = await context.newPage();
  try {
    await loginAs(bea, "b@example.com");
    await openPantry(bea);
    await openPantry(alice);
    await quick(alice, "Olive oil", "half left").click();
    await expect(packs(bea, "Olive oil")).toContainText("500 ml", SOON);
    await quick(bea, "Butter", "used up").click();
    await expect(packs(alice, "Butter")).toHaveCount(0, SOON);
    // Both use up the same pack at the same moment, and both put it on the list: it is there once.
    await Promise.all([quick(alice, "Parmesan", "used up").click(), quick(bea, "Parmesan", "used up").click()]);
    await Promise.all([alice, bea].map((p) => p.getByRole("button", { name: "Put on the list" }).click()));
    for (const page of [alice, bea]) {
      await page.goto(`/g/${HOME}/shopping`);
      await expect(line(page, "Parmesan")).toHaveCount(1, SOON);
    }
  } finally {
    await context.close();
  }
}

/** Use soon holds the two that are near their date, the typed one first called so, the other an estimate. */
export async function checkUseSoon(page: Page) {
  await openPantry(page);
  const soon = page.getByTestId("use-soon");
  await expect(soon.getByTestId("pantry-line")).toHaveCount(2);
  await expect(soon.getByTestId("pantry-line").nth(0)).toContainText(/Yogurt.*Best before|Spinach.*Estimate: about/);
  await expect(soon.getByTestId("pantry-line").filter({ hasText: "Yogurt" })).toContainText("Best before");
  await expect(soon.getByTestId("pantry-line").filter({ hasText: "Spinach" })).toContainText("Estimate: about");
  await expect(soon).toContainText("An estimate is a typical time");
  // Two packs of pasta are two lines.
  await expect(inPlace(page, "Cupboard").getByTestId("pantry-line").filter({ hasText: "Pasta" })).toHaveCount(2);
}

const picture = async (page: Page, name: string) => {
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.screenshot({ path: path.resolve(process.cwd(), `../docs/screenshots/094/${name}-${scheme}.png`), animations: "disabled" });
  }
  await page.emulateMedia({ colorScheme: "light" });
};

/** Real data, nothing stubbed. */
export async function pantryShots(page: Page, layout: Layout) {
  await openPantry(page);
  await expect(page.getByTestId("still-there").getByRole("listitem")).toHaveCount(2);
  await picture(page, `${layout}-still-there`);
  await page.getByRole("button", { name: "Not now" }).click();
  await expect(page.getByTestId("use-soon")).toBeVisible();
  await picture(page, `${layout}-use-soon`);
  await page.getByRole("button", { name: "Change Yogurt, 500 g" }).click();
  await picture(page, `${layout}-change`);
  await page.getByRole("button", { name: "Close" }).click();
  for (const name of ["Yogurt", "Spinach"]) {
    await quick(page, name, "used up").click();
    await expect(packs(page, name)).toHaveCount(0);
  }
  await expect(page.getByTestId("use-soon")).toHaveCount(0);
  await picture(page, `${layout}-used-up`); // the notice with "Put on the list" and Undo
  await expect(page.getByText("is used up")).toHaveCount(0, { timeout: 15_000 });
  await picture(page, `${layout}-normal`);

  await toList(page, layout);
  for (const name of ["Milk, 2 l", "Flour, 500 g", "Washing powder"]) await line(page, name).click();
  await expect(basket(page).getByRole("checkbox")).toHaveCount(3);
  await page.getByRole("button", { name: "Finish shopping" }).click();
  await page.getByRole("button", { name: "Correct Milk" }).click();
  await expect(page.getByText("is in the basket")).toHaveCount(0, { timeout: 15_000 });
  await picture(page, `${layout}-finish`);
}

export async function emptyShot(page: Page, layout: Layout) {
  await openPantry(page);
  await expect(page.getByText("Nothing here yet.", { exact: false })).toBeVisible();
  await picture(page, `${layout}-empty`);
}
