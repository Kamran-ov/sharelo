import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { HOME, loginAsFixtureUser, resetFixture, seedExpense } from "./helpers";
import { give, onUpload, PDF, PHOTO, rowOf, seen, shots, SIDEWAYS, UPRIGHT } from "./receipts";

// Ticket 070 in the desktop panel.
test.use({ viewport: { width: 1440, height: 900 } });
test.beforeEach(() => resetFixture());

const panel = (page: Page) => page.getByTestId("side-panel");
const row = (page: Page, text: string) => page.getByRole("row").filter({ hasText: text });

async function open(page: Page) {
  await loginAsFixtureUser(page);
  await seedExpense(page, { description: "Taxi" });
  await page.goto(`/g/${HOME}/expenses`);
  await expect(row(page, "Taxi")).toBeVisible();
}

async function type(page: Page, line: string) {
  await page.keyboard.press("n");
  await expect(panel(page).getByLabel("In one line")).toBeFocused();
  await page.keyboard.type(line);
}

test("test_a_photo_taken_sideways_is_shown_upright_desktop", async ({ page }) => {
  await open(page);
  await type(page, "12.50 mercato");
  await panel(page).getByLabel("Add files").setInputFiles(SIDEWAYS);
  expect(await seen(panel(page).getByTestId("receipt").locator("img"))).toEqual(UPRIGHT);
  await page.keyboard.press("Control+Enter");
  await expect(row(page, "mercato").getByText("1 receipt", { exact: true })).toBeAttached();
  await row(page, "mercato").locator("td").nth(6).click(); // My share: opens the row
  expect(await seen(panel(page).getByTestId("receipt").locator("img"))).toEqual(UPRIGHT);
  await panel(page).getByRole("button", { name: "Open receipt 1" }).click();
  expect(await seen(page.getByTestId("receipt-viewer").locator("img"))).toEqual(UPRIGHT);
});

test("test_drop_paste_filter_view_and_remove", async ({ page }) => {
  await open(page);
  await type(page, "12.50 mercato");
  await give(panel(page), "drop", PHOTO, "image/jpeg");
  await expect(panel(page).getByTestId("receipt")).toHaveCount(1);
  await give(panel(page).getByLabel("Description"), "paste", PHOTO, "image/jpeg");
  await expect(panel(page).getByTestId("receipt")).toHaveCount(2);
  // Beside the panel: nothing, and the form is still there.
  await give(page.getByRole("table", { name: "Expenses" }), "drop", PDF, "application/pdf");
  await expect(panel(page).getByTestId("receipt")).toHaveCount(2);
  await panel(page).getByLabel("Add files").setInputFiles(PDF);
  await expect(panel(page).getByTestId("receipt")).toHaveCount(3);
  await expect(panel(page).getByTestId("receipt").locator("img")).toHaveCount(2);
  await panel(page).getByTestId("receipt").first().scrollIntoViewIfNeeded();
  await shots(page, "desktop-form");
  await panel(page).getByRole("button", { name: "Save", exact: true }).click();
  await expect(row(page, "mercato").getByText("3 receipts", { exact: true })).toBeAttached();

  await page.getByLabel("Has receipt").click();
  await expect(page).toHaveURL(/[?&]receipt=1/);
  await expect(row(page, "Taxi")).toHaveCount(0);
  await expect(page.getByTestId("footer-count")).toContainText("All 1 filtered");
  await shots(page, "desktop-list-filter");

  await row(page, "mercato").locator("td").nth(6).click(); // My share: opens the row
  await panel(page).getByRole("button", { name: "Open receipt 1" }).click();
  const viewer = page.getByTestId("receipt-viewer");
  await expect(viewer.locator("img")).toBeVisible();
  await shots(page, "desktop-full-screen");
  await page.mouse.move(700, 450);
  await page.mouse.wheel(0, -100);
  await expect(viewer.locator("img")).toHaveAttribute("data-scale", "1.20");
  await page.keyboard.press("ArrowRight");
  await expect(viewer.getByRole("button", { name: "Next photo" })).toBeDisabled();
  await page.keyboard.press("Escape");
  await expect(viewer).toHaveCount(0);
  await expect(panel(page)).toBeVisible();

  await panel(page).getByRole("button", { name: "Remove receipt 3" }).click();
  await panel(page).getByRole("alertdialog").getByRole("button", { name: "Remove" }).click();
  await expect(panel(page).getByTestId("receipt")).toHaveCount(2);
  expect((await rowOf(page, HOME, "mercato")).receipts.map((r) => r.kind)).toEqual(["photo", "photo"]);

  await page.goto(`/g/${HOME}/settings?section=group`);
  await expect(page.getByTestId("receipt-storage")).toContainText("Receipts: 2 files");
  await shots(page, "desktop-settings");
});

test("test_a_failed_upload_can_be_retried_desktop", async ({ page }) => {
  await open(page);
  await onUpload(page, (n) => (n === 1 ? "fail" : "go"));
  await type(page, "12.50 mercato");
  await panel(page).getByLabel("Add files").setInputFiles(PHOTO);
  await panel(page).getByRole("button", { name: "Save", exact: true }).click();
  const notice = page.getByTestId("upload-notices");
  await expect(notice).toContainText("Receipt for mercato not saved.");
  await shots(page, "desktop-failed");
  await notice.getByRole("button", { name: "Retry" }).click();
  await expect(row(page, "mercato").getByText("1 receipt", { exact: true })).toBeAttached();
  await expect(notice).toHaveCount(0);
});
