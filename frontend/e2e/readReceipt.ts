// Shared by the phone and desktop specs of ticket 095. Seed: `e2e_reset --with-ai` (backend/ledger/management/ai_seed.py).
// Claude is the recorded answer of `backend/ai/e2e_fake.py`: 40 lines, 6 of them unsure. Nothing leaves the machine.
import path from "node:path";

import { expect, type Browser, type Page } from "@playwright/test";

import { HOME, seedExpense } from "./helpers";
import { openPantry, packs } from "./pantry";
import { PHOTO } from "./receipts";
import { basket, type Layout } from "./shopping";
import { operator } from "./strangers";

export const photoInput = (page: Page, layout: Layout) => page.getByTestId("read-new-receipt").getByLabel(layout === "phone" ? "Choose a photo" : "Read a receipt");
export const review = (page: Page) => page.getByTestId("receipt-review");
const lines = (page: Page, part: string) => review(page).getByRole("region", { name: part, exact: true }).getByTestId("receipt-line");
const agree = (page: Page) => page.getByRole("button", { name: "I agree, read this receipt" }).click();
const close = (page: Page) => page.getByTestId("read-receipt").getByRole("button", { name: "Close", exact: true }).first().click();

/** Agree, 40 lines, a correction, a "not food", add; and the same photo again. */
export async function checkTheWholeReceipt(page: Page, layout: Layout) {
  await openPantry(page);
  await photoInput(page, layout).setInputFiles(PHOTO);
  await expect(page.getByTestId("ai-consent")).toContainText("Anthropic");
  await agree(page);

  await expect(page.getByTestId("receipt-count")).toHaveText("38 products, 6 to check");
  await expect(page.getByTestId("please-check")).toHaveCount(6);
  await expect(lines(page, "On your list")).toHaveCount(2); // milk and bread, ticked
  await expect(lines(page, "Already at home")).toHaveCount(1);
  await expect(page.getByRole("checkbox", { name: "Butter into the pantry" })).not.toBeChecked();
  await expect(page.getByTestId("receipt-not-food")).toContainText("Dish soap");
  await expect(review(page)).toContainText("LATTE INTERO 1L");

  await page.getByRole("button", { name: "Correct Herbs" }).click();
  await page.getByLabel("Product").fill("Rosemary");
  await page.getByRole("button", { name: "Correct Rosemary" }).click();
  await page.getByRole("button", { name: "Correct Mixed seeds" }).click();
  await page.getByRole("button", { name: "Not food", exact: true }).click();
  await expect(page.getByTestId("receipt-not-food")).toContainText("Mixed seeds");
  await page.getByRole("button", { name: "Add 36 products" }).click();
  await expect(page.getByTestId("reading-added")).toHaveText(/36 products added to the pantry\./);
  await page.getByRole("button", { name: "Done" }).click();

  await expect(page.getByTestId("pantry-line")).toHaveCount(37); // and the butter that was there
  await expect(packs(page, "Rosemary")).toHaveCount(1);
  await expect(packs(page, "Still water")).toContainText("9 l");
  await expect(packs(page, "Mixed seeds")).toHaveCount(0);

  // The same photo again: nobody is asked, nothing is added.
  await photoInput(page, layout).setInputFiles(PHOTO);
  await expect(page.getByTestId("reading-added")).toContainText("in the pantry already");
  await page.getByRole("button", { name: "Done" }).click();
  await page.reload();
  await expect(page.getByTestId("pantry-line")).toHaveCount(37);
  // What was ticked left the list.
  await page.goto(`/g/${HOME}/shopping`);
  await expect(page.getByTestId("shopping-open")).toBeVisible();
  await expect(basket(page)).toHaveCount(0);
}

/**
 * The same photo on both ways, through the browser's own canvas (`lib/receiptImage.ts`) and the real routes: added to an
 * expense and read there, then chosen as a new photo in the pantry. One reading, and one call on the operator's page.
 */
export async function checkOneCallOnBothWays(page: Page, browser: Browser, layout: Layout) {
  await seedExpense(page, { description: "Mercato", amount_cents: 8000 });
  const uids: string[] = [];
  page.on("response", async (r) => {
    if (r.request().method() === "POST" && /\/(read|readings\/)$/.test(new URL(r.url()).pathname) && r.ok()) uids.push(((await r.json()) as { uid: string }).uid);
  });
  await page.goto(`/g/${HOME}/expenses`);
  // On the desktop "My share" opens the row; the other cells are edited in place.
  await (layout === "phone" ? page.getByTestId("expense-row").filter({ hasText: "Mercato" }).getByRole("button").first() : page.getByRole("row").filter({ hasText: "Mercato" }).locator("td").nth(6)).click();
  await page.getByLabel(layout === "phone" ? "Choose files" : "Add files").setInputFiles(PHOTO);
  await page.getByRole("button", { name: "Add to pantry" }).click();
  await agree(page);
  await expect(review(page)).toBeVisible();
  await expect(page.getByTestId("receipt-differs")).toHaveText("The receipt says 87.40 EUR, the expense 80.00 EUR. Nothing was changed.");
  await close(page);

  await openPantry(page);
  await photoInput(page, layout).setInputFiles(PHOTO);
  await expect(review(page)).toBeVisible();
  await expect.poll(() => uids.length).toBe(2);
  expect(uids[0]).toBe(uids[1]);
  const boss = await operator(browser);
  await expect(boss.getByText(/AI this month \(UTC\)/)).toContainText("1 call.");
  await boss.context().close();
}

/** At the end of a shopping: what was ticked comes home once, and the list is empty of it. */
export async function checkFinishWithReceipt(page: Page, layout: Layout) {
  await page.goto(`/g/${HOME}/shopping`);
  await page.getByRole("button", { name: "Finish shopping" }).click();
  await photoInput(page, layout).setInputFiles(PHOTO);
  await agree(page);
  await expect(lines(page, "On your list")).toHaveCount(2);
  await page.getByRole("button", { name: "Add 37 products and finish" }).click();
  await page.getByRole("button", { name: "Done" }).click();
  await expect(page.getByRole("button", { name: "Finish shopping" })).toHaveCount(0);
  await openPantry(page);
  await expect(packs(page, "Milk")).toHaveCount(1);
  await expect(packs(page, "Bread")).toHaveCount(1);
}

const picture = async (page: Page, name: string) => {
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.screenshot({ path: path.resolve(process.cwd(), `../docs/screenshots/095/${name}-${scheme}.png`), animations: "disabled" });
  }
  await page.emulateMedia({ colorScheme: "light" });
};

export async function readingShots(page: Page, layout: Layout) {
  await openPantry(page);
  await picture(page, `${layout}-pantry`);
  await photoInput(page, layout).setInputFiles(PHOTO);
  await expect(page.getByTestId("ai-consent")).toBeVisible();
  await picture(page, `${layout}-consent`);
  // The recorded answer comes at once; the real one takes a while, and this is what is seen meanwhile.
  let go = () => {};
  const held = new Promise<void>((done) => (go = done));
  await page.route("**/pantry/readings/", async (route) => {
    await held;
    await route.continue();
  });
  await agree(page);
  await expect(page.getByTestId("reading")).toBeVisible();
  await picture(page, `${layout}-reading`);
  go();
  await expect(review(page)).toBeVisible();
  await picture(page, `${layout}-review`);
  await page.getByTestId("please-check").nth(2).scrollIntoViewIfNeeded();
  await picture(page, `${layout}-review-unsure`);
}

export async function limitShot(page: Page, layout: Layout) {
  await openPantry(page);
  await photoInput(page, layout).setInputFiles(PHOTO);
  await agree(page);
  await expect(page.getByTestId("reading-failed")).not.toContainText("ai_");
  await expect(page.getByTestId("reading-failed")).toContainText("has used its money for reading receipts this month. It works again on 1 ");
  await expect(page.getByRole("button", { name: "Try again" })).toHaveCount(0);
  await picture(page, `${layout}-limit`);
}

export async function operatorShot(browser: Browser, viewport: { width: number; height: number }, layout: Layout) {
  const boss = await operator(browser, viewport);
  await expect(boss.getByText(/AI this month \(UTC\)/)).toContainText("$5.0000 of $5, 1 call.");
  await boss.getByText(/AI this month \(UTC\)/).scrollIntoViewIfNeeded();
  await picture(boss, `${layout}-operator`);
  await boss.context().close();
}
