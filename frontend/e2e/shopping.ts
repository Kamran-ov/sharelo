// Shared by the phone and desktop specs of ticket 093. Seed: `e2e_reset --with-shopping`
// (backend/ledger/management/shopping_seed.py): Home has the switch on and six products to buy.
import path from "node:path";

import { expect, type Browser, type Page } from "@playwright/test";

import { HOME, loginAs } from "./helpers";

export type Layout = "phone" | "desktop";
export interface ShoppingRow {
  uid: string;
  name: string;
  amount_milli: number | null;
  ticked: boolean;
}

export const line = (page: Page, name: string) => page.getByRole("checkbox", { name, exact: true });
export const openPart = (page: Page) => page.getByTestId("shopping-open");
export const basket = (page: Page) => page.getByTestId("shopping-done");

export async function openList(page: Page) {
  await page.goto(`/g/${HOME}/shopping`);
  await expect(page.getByLabel("Add a product")).toBeVisible();
  await expect(line(page, "Milk, 2 l")).toBeVisible();
}

export async function addProduct(page: Page, text: string) {
  await page.getByLabel("Add a product").fill(text);
  await page.getByLabel("Add a product").press("Enter");
  // The field is emptied when the product is stored on this device.
  await expect(page.getByLabel("Add a product")).toHaveValue("");
}

/** Within 10 seconds, the ticket's limit, and without a reload of the page. */
const SOON = { timeout: 10_000 };

/** Alice's and Bea's browsers on one list. */
export async function checkTwoPhones(browser: Browser, alice: Page, viewport: { width: number; height: number }) {
  const context = await browser.newContext({ viewport, baseURL: new URL(alice.url()).origin });
  const bea = await context.newPage();
  try {
    await loginAs(bea, "b@example.com");
    await openList(bea);
    await openList(alice);
    await bea.evaluate(() => ((window as unknown as { sameLoad: boolean }).sameLoad = true));

    await addProduct(alice, "500 g coffee");
    await expect(line(bea, "coffee, 500 g")).toBeVisible(SOON);
    await addProduct(bea, "coffee 1 kg");
    await expect(line(alice, "coffee, 1.5 kg")).toBeVisible(SOON);

    await line(alice, "Bread").click();
    await expect(basket(bea).getByRole("checkbox", { name: "Bread" })).toBeChecked(SOON);

    await alice.getByRole("button", { name: "Change Eggs" }).click();
    await alice.getByRole("button", { name: "Remove from the list" }).click();
    await expect(line(bea, "Eggs, 6 pcs")).toHaveCount(0, SOON);

    // Both tick the same line at the same time: one tick.
    await Promise.all([line(alice, "Apples, 1.5 kg").click(), line(bea, "Apples, 1.5 kg").click()]);
    for (const page of [alice, bea]) {
      await expect(basket(page).getByRole("checkbox", { name: "Apples, 1.5 kg" })).toBeChecked(SOON);
      await expect(basket(page).getByRole("checkbox")).toHaveCount(2, SOON);
    }
    expect(await bea.evaluate(() => (window as unknown as { sameLoad?: boolean }).sameLoad)).toBe(true);
  } finally {
    await context.close();
  }
}

/** Finish → the add form has Groceries, and no expense is there before Save. */
export async function checkFinish(page: Page, expensesOf: () => Promise<number>) {
  await openList(page);
  await line(page, "Bread").click();
  await line(page, "Milk, 2 l").click();
  await page.getByRole("button", { name: "Finish shopping" }).click();
  await expect(page.getByTestId("finish-text")).toHaveText("2 products done. 4 products stay on the list.");
  await page.getByRole("button", { name: "Finish and add the expense" }).click();
  await expect(page).toHaveURL(new RegExp(`/g/${HOME}/expenses$`));
  await expect(page.getByLabel("Description")).toBeVisible();
  expect(await expensesOf()).toBe(0);
  await page.getByLabel(/^Amount/).fill("23.40");
  await page.getByLabel("Description").fill("Mercato");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect.poll(expensesOf).toBe(1);
  await page.goto(`/g/${HOME}/shopping`);
  await expect(line(page, "Flour, 500 g")).toBeVisible();
  await expect(basket(page)).toHaveCount(0);
  await expect(line(page, "Bread")).toHaveCount(0);
}

const picture = async (page: Page, name: string) => {
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.screenshot({ path: path.resolve(process.cwd(), `../docs/screenshots/093/${name}-${scheme}.png`), animations: "disabled" });
  }
  await page.emulateMedia({ colorScheme: "light" });
};

/** In use, typing, the line's form, finished, and empty; real data, nothing stubbed. */
export async function shoppingShots(page: Page, layout: Layout) {
  await openList(page);
  await line(page, "Bread").click();
  await line(page, "Eggs, 6 pcs").click();
  await expect(basket(page).getByRole("checkbox")).toHaveCount(2);
  await expect(page.getByRole("status").filter({ hasText: "basket" })).toHaveCount(0, { timeout: 15_000 }); // the notice with Undo
  await picture(page, `${layout}-in-use`);
  await page.getByLabel("Add a product").fill("mil 1 l");
  await expect(page.getByRole("group", { name: "Bought before" })).toBeVisible();
  await picture(page, `${layout}-typing`);
  await page.getByLabel("Add a product").fill("");
  await page.getByRole("button", { name: "Change Milk" }).click();
  await picture(page, `${layout}-change`);
  await page.getByRole("button", { name: "Close" }).click();
  await page.getByRole("button", { name: "Finish shopping" }).click();
  await picture(page, `${layout}-finish`);
  await page.getByRole("button", { name: "Finish", exact: true }).click();
  await expect(basket(page)).toHaveCount(0);
  await picture(page, `${layout}-finished`);
  for (const name of ["Apples, 1.5 kg", "Milk, 2 l", "Flour, 500 g", "Washing powder"]) await line(page, name).click();
  await expect(openPart(page)).toContainText("Everything is in the basket.");
  await page.getByRole("button", { name: "Finish shopping" }).click();
  await page.getByRole("button", { name: "Finish", exact: true }).click();
  await expect(openPart(page)).toContainText("Nothing to buy");
  await expect(page.getByText("Shopping finished")).toHaveCount(0, { timeout: 15_000 });
  await picture(page, `${layout}-empty`);
}

/** Nothing of 093 in a group without the switch, and its server is never asked for a list. */
export async function checkWithoutSwitch(page: Page, layout: Layout) {
  const asked: string[] = [];
  page.on("request", (r) => void (/\/(shopping|pantry)\//.test(r.url()) && asked.push(r.url())));
  for (const tab of ["expenses", "balances", "insights", "recurring"]) {
    await page.goto(`/g/${HOME}/${tab}`);
    await page.waitForLoadState("networkidle");
    await expect(page.getByRole("link", { name: "Shopping" })).toHaveCount(0);
  }
  await page.goto(`/g/${HOME}/shopping`);
  await expect(page).toHaveURL(new RegExp(`/g/${HOME}/expenses$`));
  expect(asked).toEqual([]);
  // The one new thing, and what it does.
  await page.goto(`/g/${HOME}/settings${layout === "desktop" ? "?section=group" : ""}`);
  await page.getByLabel("Pantry & meals").click();
  await expect(page.getByRole("link", { name: "Shopping" })).toBeVisible();
  await page.getByRole("link", { name: "Shopping" }).click();
  await expect(page.getByText("Nothing to buy", { exact: false })).toBeVisible();
}
