import path from "node:path";

import type { Page } from "@playwright/test";

import { expect } from "./fixtures";
import { apiCall, HOME } from "./helpers";
import { latestMailWith } from "./mail";

// Ticket 083, both layouts. Seed: `backend/ledger/management/pay_seed.py`. Alice owes Bea 34.20 in Home; Bea owes
// Alice 12.00 in "Weekend".
export type Layout = "phone" | "desktop";

const BEAS_IBAN = "NL91ABNA0417164300";
const QUESTION = "Did you pay 34.20 EUR to Bea?";

/** The service's page, served by the test: no request leaves the machine. Returns the addresses asked for. */
async function servePayPal(page: Page): Promise<string[]> {
  const asked: string[] = [];
  await page.context().route(/^https?:\/\/(?!localhost|127\.0\.0\.1)/, async (route) => {
    asked.push(route.request().url());
    await route.fulfill({ contentType: "text/html", body: "<h1>PayPal, played by the test</h1>" });
  });
  return asked;
}

/** Everything the group's money pages are made of, as text. */
async function money(page: Page): Promise<string> {
  const parts = await Promise.all(["balances", "settlements"].map((what) => page.request.get(`/api/groups/${HOME}/${what}/`)));
  for (const p of parts) expect(p.ok()).toBe(true);
  return (await Promise.all(parts.map((p) => p.text()))).join("\n");
}

const settled = async (page: Page) => (await apiCall(page, "GET", `/groups/${HOME}/settlements/`)) as { amount_cents: number }[];

export async function weekendId(page: Page): Promise<number> {
  const list = (await apiCall(page, "GET", "/groups/")) as { id: number; name: string }[];
  return list.find((g) => g.name === "Weekend")!.id;
}

export async function openPay(page: Page) {
  await page.goto(`/g/${HOME}/balances`);
  await page.getByRole("button", { name: /^Pay( Bea)?$/ }).click();
  await expect(page.getByTestId("pay-amount")).toHaveText("34.20 EUR to Bea");
}

async function openPayPal(page: Page) {
  const [paypal] = await Promise.all([page.context().waitForEvent("page"), page.getByRole("link", { name: "Open PayPal" }).click()]);
  await expect(paypal.getByRole("heading")).toHaveText("PayPal, played by the test");
  return paypal;
}

/** KEY: a link, coming back, a reload and No write nothing; only Yes does. */
export async function checkOpeningALinkRecordsNothing(page: Page) {
  const asked = await servePayPal(page);
  const before = await money(page);
  expect(before).toContain("3420");
  await openPay(page);

  const paypal = await openPayPal(page);
  expect(asked.filter((u) => !u.includes("favicon"))).toEqual(["https://paypal.me/beajansen/34.20EUR"]);
  expect(await money(page)).toBe(before);
  await paypal.close();
  await expect(page.getByText(QUESTION)).toBeVisible();
  expect(await money(page)).toBe(before);

  // The phone threw the page away meanwhile; another page of the app asks.
  await page.goto(`/g/${HOME}/expenses`);
  await expect(page.getByText(QUESTION)).toBeVisible();
  await page.getByRole("button", { name: "No", exact: true }).click();
  await expect(page.getByText(QUESTION)).toHaveCount(0);
  await page.reload();
  await expect(page.getByLabel("Add expense")).toBeEnabled();
  await expect(page.getByText(QUESTION)).toHaveCount(0);
  expect(await money(page)).toBe(before);

  await openPay(page);
  await (await openPayPal(page)).close();
  await page.getByRole("button", { name: "Yes, record it" }).click();
  await expect(page.getByText("Payment recorded")).toBeVisible();
  expect((await settled(page)).map((s) => s.amount_cents)).toEqual([3420]);
  await expect(page.getByTestId("top-card")).toHaveText("all settled");
}

/** Two tabs saw the same debt: the second Yes finds the first. */
export async function checkTwoTabsRecordOnce(page: Page) {
  await servePayPal(page);
  await openPay(page);
  const other = await page.context().newPage();
  await openPay(other);
  await (await openPayPal(page)).close();
  await (await openPayPal(other)).close();
  await Promise.all([page, other].map((p) => p.getByRole("button", { name: "Yes, record it" }).click()));
  await expect.poll(async () => (await settled(page)).length).toBe(1);
  await expect(page.getByTestId("top-card")).toHaveText("all settled");
  await other.reload();
  await expect(other.getByTestId("top-card")).toHaveText("all settled");
  expect(await settled(page)).toHaveLength(1);
}

/** The code on the screen is the server's, square by square, with the empty margin around it. */
export async function checkQrCode(page: Page) {
  await openPay(page);
  await page.getByRole("button", { name: "Show QR code" }).click();
  const code = page.getByTestId("pay-qr");
  await expect(code).toBeVisible();
  const bank = (await (await page.request.get(`/api/groups/${HOME}/pay/${await beaInHome(page)}/`)).json()) as { bank: { iban: string; qr: string[] } };
  expect(bank.bank.iban).toBe(BEAS_IBAN);
  const rows = bank.bank.qr;
  await page.emulateMedia({ colorScheme: "dark" });
  const drawn = await code.evaluate((svg: SVGSVGElement, size) => {
    const p = svg.querySelector("path")!;
    const point = svg.createSVGPoint();
    const at = (x: number, y: number) => {
      point.x = x + 0.5;
      point.y = y + 0.5;
      return p.isPointInFill(point) ? "1" : "0";
    };
    const style = getComputedStyle(svg);
    return {
      rows: Array.from({ length: size }, (_, y) => Array.from({ length: size }, (_, x) => at(x, y)).join("")),
      box: svg.getAttribute("viewBox"),
      colours: [style.color, style.backgroundColor],
    };
  }, rows.length);
  expect(drawn.rows).toEqual(rows);
  expect(drawn.box).toBe(`-4 -4 ${rows.length + 8} ${rows.length + 8}`);
  expect(drawn.colours).toEqual(["rgb(0, 0, 0)", "rgb(255, 255, 255)"]);
  await page.emulateMedia({ colorScheme: "light" });
}

async function beaInHome(page: Page): Promise<number> {
  const detail = (await apiCall(page, "GET", `/groups/${HOME}/`)) as { members: { id: number; display_name: string }[] };
  return detail.members.find((m) => m.display_name === "Bea")!.id;
}

export async function openDetails(page: Page, layout: Layout) {
  await page.goto(layout === "phone" ? "/account" : "/settings?section=payment-details");
  await expect(page.getByTestId("payment-details")).toBeVisible();
}

/** Entering details: the password, the mail, and that a wrong IBAN says so. */
export async function checkEnteringDetails(page: Page, layout: Layout) {
  await openDetails(page, layout);
  const save = page.getByRole("button", { name: "Save payment details" });
  await page.getByTestId("pay-detail-iban").fill("DE89 3704 0044 0532 0130 01");
  await page.getByTestId("pay-detail-iban_holder").fill("Alice Smit");
  await page.getByTestId("pay-detail-password").fill("password1234");
  await save.click();
  const form = page.getByTestId("payment-details");
  await expect(form.getByRole("alert")).toHaveText("This IBAN is not correct. Check every digit.");
  await page.getByTestId("pay-detail-iban").fill("DE89 3704 0044 0532 0130 00");
  await page.getByTestId("pay-detail-password").fill("not-my-password");
  await save.click();
  await expect(form.getByRole("alert")).toHaveText("That is not your current password.");
  await page.getByTestId("pay-detail-password").fill("password1234");
  await save.click();
  await expect(page.getByTestId("payment-details-saved")).toHaveText("Saved. We sent an email about it to a@example.com.");
  const mail = await latestMailWith("a@example.com", "payment details");
  expect(mail).toContain("IBAN, account holder");
  expect(mail).not.toContain("0532");
  await page.reload();
  await expect(page.getByTestId("pay-detail-iban")).toHaveValue("DE89 3704 0044 0532 0130 00");
}

export async function openRemind(page: Page) {
  await page.goto(`/g/${await weekendId(page)}/balances`);
  await page.getByRole("button", { name: /^Remind( Bea)?$/ }).click();
  await expect(page.getByLabel("Message")).toHaveValue('Hi Bea, a friendly reminder: 12.00 EUR to me is still open in "Weekend". Thanks!');
}

export async function checkRemindTwice(page: Page) {
  await openRemind(page);
  await page.getByRole("button", { name: "Send a notification" }).click();
  await expect(page.getByTestId("remind-result")).toHaveText("Sent to Bea.");
  await openRemind(page);
  await page.getByRole("button", { name: "Send a notification" }).click();
  await expect(page.getByTestId("remind").getByRole("alert")).toHaveText(/^Bea was already reminded on \d+ \w+\. You can send the next one from \d+ \w+, \d\d:\d\d\.$/);
}

/** From the seeded data, light and dark. */
export async function payShots(page: Page, layout: Layout) {
  await servePayPal(page);
  const save = async (name: string) => {
    await page.waitForLoadState("networkidle");
    for (const scheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      await page.screenshot({ path: path.resolve(process.cwd(), `../docs/screenshots/083/${layout}-${name}-${scheme}.png`) });
    }
    await page.emulateMedia({ colorScheme: "light" });
  };
  await page.goto(`/g/${HOME}/balances`);
  await expect(page.getByRole("button", { name: /^Pay( Bea)?$/ })).toBeVisible();
  await save("balances");
  await openPay(page);
  await save("pay");
  await page.getByRole("button", { name: "Show QR code" }).click();
  await page.getByTestId("pay-qr").scrollIntoViewIfNeeded();
  await save("qr");
  await page.goto(`/g/${HOME}/expenses`);
  await expect(page.getByText(QUESTION)).toBeVisible();
  await save("question");
  await page.getByRole("button", { name: "No", exact: true }).click();
  await checkRemindTwice(page);
  await save("remind-refused");
  await openDetails(page, layout);
  await page.getByTestId("pay-detail-iban").fill("DE89 3704 0044 0532 0130 00");
  await page.getByTestId("pay-detail-iban_holder").fill("Alice Smit");
  await page.getByTestId("pay-detail-password").scrollIntoViewIfNeeded();
  await save("details");
}
