import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { HOME, resetFixture, today } from "./helpers";
import { addByLine, backOnline, Device, dumpStorage, openOnline, Server, waiting } from "./offline";

// Ticket 073. Every test has a device of its own behind a proxy; see offline.ts.
let phone: Device;
let alice: Server;

test.beforeEach(async () => {
  resetFixture();
  phone = new Device();
  await phone.line.up();
  alice = await Server.as("a@example.com");
});
test.afterEach(async () => {
  await phone.throwAway();
  await alice.close();
});

test("test_three_added_offline_arrive_exactly_once_after_reopening", async () => {
  test.setTimeout(90_000);
  await alice.call("POST", `/groups/${HOME}/expenses/`, { description: "Before", amount_cents: 1000, date: today(), category: await general(), payer_member: 1, preset: "half" });
  let page = await phone.open();
  await openOnline(page);
  await expect(page.getByTestId("hero-total")).toHaveText("5.00 EUR");

  await phone.line.down();
  await page.reload();
  await expect(page.getByText("Before")).toBeVisible();
  await addByLine(page, "12.50 mercato");
  await addByLine(page, "8 bakery");
  await addByLine(page, "20 usd taxi");
  await expect(waiting(page)).toHaveCount(3);

  await phone.close();
  page = await phone.open();
  await page.goto(`/g/${HOME}/expenses`);
  await expect(waiting(page)).toHaveCount(3);
  await expect(page.getByTestId("hero-total")).toHaveText("5.00 EUR");
  await expect(page.getByTestId("as-of")).toContainText("As of");
  expect(await alice.rows()).toHaveLength(1);

  // Nothing tells the browser that the server is back: the app finds out by itself, within 30 seconds.
  await phone.line.up();
  await expect(waiting(page)).toHaveCount(0, { timeout: 45_000 });
  const added = async () => (await alice.rows()).filter((r) => r.description !== "Before").map((r) => [r.description, r.original_amount_cents, r.original_currency, r.amount_cents]);
  // USD at the rate of its date: 20.00 / 1.10 per EUR.
  const three = [["taxi", 2000, "USD", 1818], ["bakery", 800, "EUR", 800], ["mercato", 1250, "EUR", 1250]];
  expect((await added()).sort()).toEqual(three.sort());
  await page.reload();
  await expect(page.getByTestId("expense-row")).toHaveCount(4);
  await expect(waiting(page)).toHaveCount(0);
  expect(await added()).toHaveLength(3);
});

const POST = { method: "POST", path: /^\/api\/groups\/\d+\/expenses\/$/ };

test.describe("test_a_lost_answer_still_makes_one_expense", () => {
  /** The server has the expense; the phone never heard of it. */
  async function lose() {
    const page = await phone.open();
    await openOnline(page);
    phone.line.break({ ...POST, act: "lose the answer" });
    await addByLine(page, "12.50 mercato");
    await expect(waiting(page)).toHaveCount(1);
    expect(await alice.rows()).toHaveLength(1);
    await phone.line.down();
    phone.line.heal();
    return page;
  }

  test("untouched", async () => {
    const page = await lose();
    await backOnline(page, phone);
    await expect(waiting(page)).toHaveCount(0);
    await expect(page.getByTestId("expense-row")).toHaveCount(1);
    expect(await alice.rows()).toHaveLength(1);
  });

  test("edited in between", async () => {
    const page = await lose();
    await waiting(page).click();
    const form = page.getByRole("dialog", { name: "Waiting expense" });
    await form.getByLabel(/^Amount/).fill("13.50");
    await form.getByRole("button", { name: "Save", exact: true }).click();
    await expect(waiting(page)).toContainText("13.50");
    await backOnline(page, phone);
    await expect(waiting(page)).toHaveCount(0);
    expect((await alice.rows()).map((r) => r.amount_cents)).toEqual([1350]);
  });

  test("deleted in between", async () => {
    const page = await lose();
    await waiting(page).click();
    const form = page.getByRole("dialog", { name: "Waiting expense" });
    await form.getByRole("button", { name: "Delete", exact: true }).click();
    await form.getByRole("button", { name: "Delete for good" }).click();
    await expect(waiting(page)).toContainText("Deleting");
    await backOnline(page, phone);
    await expect(waiting(page)).toHaveCount(0);
    expect(await alice.rows()).toHaveLength(0);
  });
});

async function general(): Promise<number> {
  const tree = await alice.call<{ children: { id: number; name: string }[] }[]>("GET", "/categories/");
  return tree.flatMap((p) => p.children).find((k) => k.name === "General")!.id;
}

// ---- KEY 4: nothing stays behind ----

/** Texts that only this person's data holds. */
const MARKS = ["Secretstew", "Secretwine", "Secretflat", "Alice", "a@example.com", "777.77", "77777"];
const found = (dump: string) => MARKS.filter((m) => dump.includes(m));

async function openMarked(page: Page) {
  await alice.call("POST", `/groups/${HOME}/expenses/`, { description: "Secretstew", amount_cents: 77777, date: today(), category: await general(), payer_member: 1, preset: "personal" });
  const flat = await alice.call<{ id: number }>("POST", "/groups/", { name: "Secretflat", currency: "EUR", as_main: false });
  await openOnline(page, flat.id);
  await page.goto(`/g/${HOME}/balances`);
  await expect(page.getByTestId("top-card")).toBeVisible();
  await page.goto(`/g/${HOME}/insights`);
  await page.waitForLoadState("networkidle");
  await page.goto(`/g/${HOME}/expenses`);
  await expect(page.getByText("Secretstew")).toBeVisible();
}

const PIXEL = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==", "base64");

test("test_after_sign_out_no_expense_data_is_in_browser_storage", async () => {
  const page = await phone.open();
  await openMarked(page);
  await phone.line.down();
  await page.getByRole("button", { name: "Add expense" }).click();
  await page.getByLabel("In one line").fill("7 secretwine");
  await page.getByLabel("Description").fill("Secretwine");
  await page.getByLabel("Choose files").setInputFiles({ name: "r.png", mimeType: "image/png", buffer: PIXEL });
  await expect(page.getByTestId("receipt")).toHaveCount(1);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(waiting(page)).toHaveCount(1);

  // The search finds what it looks for, or "nothing found" below would prove nothing.
  const before = await dumpStorage(page);
  console.log(`before signing out: ${before.length} characters, marks found: ${found(before).join(", ")}`);
  expect(found(before)).toEqual(expect.arrayContaining(["Secretstew", "Secretwine", "Secretflat", "Alice", "a@example.com", "77777"]));
  expect(before).toContain("JFIF"); // the receipt, redrawn as a JPEG

  // Back online the POST never gets through, so the row is still there when signing out.
  phone.line.break({ ...POST, act: { status: 503, body: "<html>down</html>", type: "text/html" } });
  await phone.line.up();
  await page.goto("/groups");
  await page.getByRole("button", { name: "Sign out" }).click();
  const ask = page.getByRole("dialog", { name: "Sign out" });
  await expect(ask).toContainText("1 expense is not sent yet");
  await ask.getByRole("button", { name: "Sign out and delete it" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.waitForLoadState("networkidle");
  const after = await dumpStorage(page);
  console.log(`after signing out: ${after.length} characters, marks found: ${found(after).join(", ") || "none"}`);
  expect(found(after)).toEqual([]);
  expect(after).not.toContain("JFIF");
});
