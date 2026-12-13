import path from "node:path";

import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { HOME, loginAsFixtureUser, resetFixture, uploadBank } from "./helpers";

// Ticket 062 on the phone (390×844, `phone` project): Include ticks, the review Menu, Import as shown.
test.beforeEach(() => resetFixture("--with-bank-formats"));

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/062");
const shoot = (page: Page, name: string) => page.screenshot({ path: path.join(SHOTS, `${name}.png`) });

function payments(n: number) {
  const lines = ["Type,Product,Started Date,Completed Date,Description,Amount,Fee,Currency,State,Balance"];
  for (let i = 0; i < n; i += 1) {
    const day = `2026-11-${String(2 + i).padStart(2, "0")}`;
    lines.push(`CARD_PAYMENT,Current,${day} 10:00:00,${day} 10:00:30,Phone shop ${i + 1},-2${i}.40,0.00,EUR,COMPLETED,1000.00`);
  }
  return { name: "phone.csv", mimeType: "text/csv", buffer: Buffer.from(lines.join("\n") + "\n") };
}

const menu = async (page: Page, item: string) => {
  await page.getByTestId("review-menu").click();
  await page.getByRole("menuitem", { name: item }).click();
};

test("test_phone_menu_exclude_all_then_import_two", async ({ page }) => {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/bank-import`);
  await uploadBank(page, payments(5));
  await expect(page.getByTestId("upload-result")).toBeVisible();
  await expect(page.getByTestId("bank-row")).toHaveCount(5);
  const importButton = page.getByTestId("import-chosen");
  await expect(importButton).toHaveText("Import 5 as shown");

  await page.getByTestId("review-menu").click();
  await expect(page.getByRole("menu")).toBeVisible();
  await shoot(page, "phone-review-menu");
  await page.getByRole("menuitem", { name: "Exclude all shown" }).click();
  await expect(importButton).toHaveCount(0);

  await page.getByRole("checkbox", { name: "Include Phone shop 1" }).check();
  await page.getByRole("checkbox", { name: "Include Phone shop 4" }).check();
  await expect(importButton).toHaveText("Import 2 as shown");
  await page.evaluate(() => window.scrollTo(0, 0));
  await shoot(page, "phone-import-bar");

  await menu(page, "Include all shown");
  await expect(importButton).toHaveText("Import 5 as shown");
  await menu(page, "Exclude all shown");
  await page.getByRole("checkbox", { name: "Include Phone shop 1" }).check();
  await page.getByRole("checkbox", { name: "Include Phone shop 4" }).check();

  await importButton.click();
  await expect(page.getByTestId("import-result")).toContainText("2 added");
  await page.getByTestId("import-result").getByRole("button", { name: "Done" }).click();
  await expect(page.getByTestId("chip-to_review")).toContainText("3");
  await expect(page.getByTestId("chip-done")).toContainText("2");
  await expect(page.getByTestId("chip-skipped")).toContainText("0");
  await expect(page.getByTestId("bank-row")).toHaveCount(3);
  await expect(importButton).toHaveCount(0);
});
