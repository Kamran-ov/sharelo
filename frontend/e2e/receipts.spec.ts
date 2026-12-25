import { readFileSync } from "node:fs";

import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { expectNoHorizontalScroll, HOME, loginAsFixtureUser, resetFixture, seedExpense } from "./helpers";
import { onUpload, PDF, PHOTO, rowOf, seen, shots, SIDEWAYS, UPRIGHT } from "./receipts";

// Ticket 070 on the phone.
test.beforeEach(() => resetFixture());

const form = (page: Page) => page.getByRole("dialog", { name: "New expense" });
const edit = (page: Page) => page.getByRole("dialog", { name: "Edit expense" });
const row = (page: Page, text: string) => page.getByTestId("expense-row").filter({ hasText: text });
const choose = (page: Page, ...files: string[]) => page.getByLabel("Choose files").setInputFiles(files);

async function open(page: Page) {
  await loginAsFixtureUser(page);
  await page.goto(`/g/${HOME}/expenses`);
  await expect(page.getByRole("button", { name: "Add expense" })).toBeEnabled();
}

async function type(page: Page, line: string) {
  await page.getByRole("button", { name: "Add expense" }).click();
  await expect(form(page).getByLabel("In one line")).toBeFocused();
  await page.keyboard.type(line);
}

const save = (page: Page) => form(page).getByRole("button", { name: "Save", exact: true }).click();

async function saved(page: Page, name: string, receipts: number) {
  await expect(row(page, name).getByText(receipts === 1 ? "1 receipt" : `${receipts} receipts`, { exact: true })).toBeAttached();
  await expect(page.getByText("uploading…")).toHaveCount(0);
}

test("test_a_photo_taken_sideways_is_shown_upright", async ({ page }) => {
  await open(page);
  await type(page, "12.50 mercato");
  await choose(page, SIDEWAYS);
  expect(await seen(form(page).getByTestId("receipt").locator("img"))).toEqual(UPRIGHT);
  await save(page);
  await saved(page, "mercato", 1);
  await page.reload();
  await row(page, "mercato").getByRole("button").click();
  expect(await seen(edit(page).getByTestId("receipt").locator("img"))).toEqual(UPRIGHT);
  await edit(page).getByRole("button", { name: "Open receipt 1" }).click();
  expect(await seen(page.getByTestId("receipt-viewer").locator("img"))).toEqual(UPRIGHT);
  expect((await rowOf(page, HOME, "mercato")).receipts[0]).toMatchObject({ width: 800, height: 600 });
});

test("test_what_the_browser_sends_holds_no_place", async ({ page }) => {
  expect(readFileSync(SIDEWAYS).includes("Zqxgps")).toBe(true);
  // Playwright does not hand out the body of a file upload, so the page notes what it gives to fetch.
  await page.addInitScript(() => {
    const send = window.fetch;
    window.fetch = async (url, init) => {
      if (init?.body instanceof FormData) (window as unknown as { sent: number[] }).sent = [...new Uint8Array(await (init.body.get("file") as File).arrayBuffer())];
      return send(url, init);
    };
  });
  await open(page);
  await type(page, "12.50 mercato");
  await choose(page, SIDEWAYS);
  await save(page);
  await saved(page, "mercato", 1);
  const body = Buffer.from(await page.evaluate(() => (window as unknown as { sent: number[] }).sent));
  expect(body.subarray(0, 3)).toEqual(Buffer.from([0xff, 0xd8, 0xff]));
  expect(body.includes("Zqxgps")).toBe(false);
  expect(body.includes("Exif")).toBe(false);
});

test("test_receipts_from_adding_to_removing", async ({ page }) => {
  await open(page);
  await seedExpense(page, { description: "Taxi" });
  await type(page, "12.50 mercato");
  await choose(page, PHOTO, PDF);
  await expect(form(page).getByTestId("receipt")).toHaveCount(2);
  await expect(form(page).getByTestId("receipt").locator("img")).toBeVisible();
  await form(page).getByRole("button", { name: "Choose files" }).evaluate((el) => el.scrollIntoView({ block: "center" }));
  await expectNoHorizontalScroll(page);
  await shots(page, "phone-form");
  await save(page);
  await saved(page, "mercato", 2);

  // The filter: only the one with a receipt, in the address too.
  await page.getByRole("button", { name: "Filters" }).click();
  await page.getByLabel("Has receipt").check();
  await page.getByRole("button", { name: "Show results" }).click();
  await expect(page).toHaveURL(/[?&]receipt=1/);
  await expect(page.getByTestId("chip-receipt")).toContainText("Has receipt");
  await expect(page.getByTestId("expense-row")).toHaveCount(1);
  await expectNoHorizontalScroll(page);
  await shots(page, "phone-list-filter");

  await row(page, "mercato").getByRole("button").click();
  await edit(page).getByRole("button", { name: "Open receipt 1" }).click();
  const viewer = page.getByTestId("receipt-viewer");
  await expect(viewer.locator("img")).toBeVisible();
  await shots(page, "phone-full-screen");
  await viewer.getByRole("button", { name: "Zoom in" }).click();
  await expect(viewer.locator("img")).toHaveAttribute("data-scale", "1.50");
  const stage = (await page.getByTestId("receipt-stage").boundingBox())!;
  for (let i = 0; i < 2; i++) await page.touchscreen.tap(stage.x + 180, stage.y + 300);
  await expect(viewer.locator("img")).toHaveAttribute("data-scale", "1.00"); // double tap
  const download = page.waitForEvent("download");
  await viewer.getByRole("link", { name: "Download" }).click();
  expect((await download).suggestedFilename()).toMatch(/^\d{4}-\d\d-\d\d-mercato-1\.jpg$/);
  await viewer.getByRole("button", { name: "Close photo" }).click();
  await expect(edit(page)).toBeVisible();

  const pdf = page.waitForEvent("download");
  await edit(page).getByRole("link", { name: "Download receipt 2" }).click();
  expect((await pdf).suggestedFilename()).toMatch(/mercato-2\.pdf$/);

  await edit(page).getByRole("button", { name: "Remove receipt 1" }).click();
  await edit(page).getByRole("alertdialog").getByRole("button", { name: "Remove" }).click();
  await expect(edit(page).getByTestId("receipt")).toHaveCount(1);
  await page.keyboard.press("Escape");
  await saved(page, "mercato", 1);

  await page.goto(`/g/${HOME}/settings`);
  await expect(page.getByTestId("receipt-storage")).toContainText("Receipts: 1 file");
  await expect(page.getByTestId("receipt-storage")).toContainText("deleted, erased within 30 days");
  await page.getByTestId("receipt-storage").scrollIntoViewIfNeeded();
  await shots(page, "phone-settings");
});

test("test_an_upload_that_fails_once_is_retried_and_stored_once", async ({ page }) => {
  await open(page);
  let release = () => undefined as void;
  const held = new Promise<void>((r) => (release = r));
  const count = await onUpload(page, async (n) => {
    if (n === 1) await held;
    return undefined as void;
  });
  await type(page, "12.50 mercato");
  await choose(page, PHOTO);
  await expect(form(page).getByTestId("receipt").locator("img")).toBeVisible();
  await save(page);
  await expect(row(page, "mercato").getByText("1 receipt uploading…")).toBeVisible();
  await shots(page, "phone-uploading");
  await page.context().setOffline(true);
  release();
  const notice = page.getByTestId("upload-notices");
  await expect(notice).toContainText("Receipt for mercato not saved.");
  await expectNoHorizontalScroll(page);
  await shots(page, "phone-failed");
  await page.context().setOffline(false);
  await notice.getByRole("button", { name: "Retry" }).click();
  await expect(notice).toHaveCount(0);
  await saved(page, "mercato", 1);
  expect(count()).toBe(2);
  expect((await rowOf(page, HOME, "mercato")).receipts).toHaveLength(1);
});

test("test_the_address_of_a_receipt_opens_nothing_without_access", async ({ page, browser, baseURL }) => {
  await open(page);
  await type(page, "12.50 mercato");
  await choose(page, PHOTO);
  await save(page);
  await saved(page, "mercato", 1);
  const { id, receipts } = await rowOf(page, HOME, "mercato");
  const address = `/api/groups/${HOME}/expenses/${id}/receipts/${receipts[0].id}/`;
  const status = async () => (await page.request.get(address)).status();
  expect(await status()).toBe(200);
  const stranger = await browser.newContext({ baseURL });
  expect((await stranger.request.get(address)).status()).toBe(404);
  await stranger.close();

  // The expense goes, its receipt with it.
  await row(page, "mercato").getByRole("button").click();
  await edit(page).getByRole("button", { name: "Delete" }).click();
  await edit(page).getByRole("button", { name: "Delete for good" }).click();
  await expect(row(page, "mercato")).toHaveCount(0);
  expect(await status()).toBe(404);

  // And after signing out the photo is not in the browser's cache either.
  await type(page, "5 pane");
  await choose(page, PHOTO);
  await save(page);
  await saved(page, "pane", 1);
  const other = await rowOf(page, HOME, "pane");
  const photo = `/api/groups/${HOME}/expenses/${other.id}/receipts/${other.receipts[0].id}/`;
  expect((await page.goto(photo))!.status()).toBe(200);
  await page.context().clearCookies();
  expect((await page.goto(photo))!.status()).toBe(404);
});
