import path from "node:path";

import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { HOME, loginAsFixtureUser, resetFixture, uploadBank } from "./helpers";

// Ticket 062: the Include header box on the desktop bank review (1440×900, `desktop` project).
test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(() => resetFixture("--with-bank-formats"));

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/062");
const shoot = (page: Page, name: string) => page.screenshot({ path: path.join(SHOTS, `${name}.png`) });

/** Six card payments on distinct days and amounts through Alice's Revolut format: nothing flagged. */
function sixPayments(prefix = "Six") {
  const lines = ["Type,Product,Started Date,Completed Date,Description,Amount,Fee,Currency,State,Balance"];
  for (let i = 0; i < 6; i += 1) {
    const day = `2026-11-${String(2 + i).padStart(2, "0")}`;
    lines.push(`CARD_PAYMENT,Current,${day} 10:00:00,${day} 10:00:30,${prefix} shop ${i + 1},-1${i}.50,0.00,EUR,COMPLETED,1000.00`);
  }
  return { name: `${prefix.toLowerCase()}.csv`, mimeType: "text/csv", buffer: Buffer.from(lines.join("\n") + "\n") };
}

test("test_header_exclude_then_two_rows_imports_exactly_two_and_skips_none", async ({ page }) => {
  // KEY (062): fails without the header box (step 1) and if excluded rows are sent as Skips.
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/bank-import`);
  await uploadBank(page, sixPayments());
  await expect(page.getByTestId("upload-result")).toBeVisible();
  const review = page.getByRole("table", { name: "Bank rows to review" });
  await expect(review.locator("tbody tr[data-row]")).toHaveCount(6);
  const importButton = page.getByTestId("import-chosen");
  await expect(importButton).toHaveText("Import 6");

  const header = page.getByTestId("include-all");
  await expect(header).toBeChecked();
  await header.click();
  await expect(importButton).toHaveText("Import 0");
  await expect(header).not.toBeChecked();

  await review.getByRole("checkbox", { name: "Include Six shop 2" }).check();
  await review.getByRole("checkbox", { name: "Include Six shop 5" }).check();
  await expect(importButton).toHaveText("Import 2");
  await expect.poll(() => header.evaluate((el) => (el as HTMLInputElement).indeterminate)).toBe(true);
  await page.evaluate(() => window.scrollTo(0, 0));
  await shoot(page, "desktop-include-header-mixed");

  await importButton.click();
  await expect(page.getByTestId("import-result")).toContainText("2 added");
  await expect(page.getByTestId("import-result")).not.toContainText("skipped");
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("chip-to_review")).toContainText("4");
  await expect(page.getByTestId("chip-done")).toContainText("2");
  await expect(page.getByTestId("chip-skipped")).toContainText("0");
  await expect(review.locator("tbody tr[data-row]")).toHaveCount(4);
  await expect(review.getByRole("checkbox", { name: "Include Six shop 2" })).toHaveCount(0);
  // The four left stay excluded until the person decides.
  await expect(importButton).toHaveText("Import 0");
});
