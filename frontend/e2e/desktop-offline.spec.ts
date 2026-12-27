import { expect, test } from "./fixtures";
import { HOME, resetFixture } from "./helpers";
import { backOnline, Device, dumpStorage, openOnline, Server, shots, waiting } from "./offline";

// Ticket 073 on a computer; the phone's spec is offline.spec.ts.
let computer: Device;
let alice: Server;

test.beforeEach(async () => {
  resetFixture();
  computer = new Device(1, { width: 1440, height: 900 });
  await computer.line.up();
  alice = await Server.as("a@example.com");
});
test.afterEach(async () => {
  await computer.throwAway();
  await alice.close();
});

const add = async (page: import("@playwright/test").Page, line: string) => {
  await page.getByRole("button", { name: "Add expense" }).click();
  await page.getByLabel("In one line").fill(line);
  await page.keyboard.press("Control+Enter");
  await expect(page.getByLabel("In one line")).toHaveCount(0);
};

test("test_desktop_added_offline_edited_and_sent_once", async () => {
  const page = await computer.open();
  await openOnline(page);
  await computer.line.down();
  await page.reload();
  await add(page, "12.50 mercato");
  await expect(page.getByText("mercato waits on this device")).toBeVisible();
  await add(page, "8 bakery");
  await expect(waiting(page)).toHaveCount(2);
  await waiting(page).filter({ hasText: "bakery" }).click();
  const panel = page.getByRole("dialog", { name: "Waiting expense" });
  await panel.getByLabel(/^Amount/).fill("9");
  await panel.getByRole("button", { name: "Save", exact: true }).click();
  await expect(waiting(page).filter({ hasText: "bakery" })).toContainText("9.00 EUR");
  await shots(page, "desktop-waiting-list");
  await backOnline(page, computer);
  await expect(waiting(page)).toHaveCount(0);
  await expect(page.getByText("2 expenses sent")).toBeVisible();
  expect((await alice.rows()).map((r) => [r.description, r.amount_cents]).sort()).toEqual([["bakery", 900], ["mercato", 1250]]);
});

test("test_after_sign_out_no_expense_data_is_in_browser_storage", async () => {
  const page = await computer.open();
  await openOnline(page);
  await computer.line.down();
  await add(page, "7 secretwine");
  await expect(waiting(page)).toHaveCount(1);
  expect(await dumpStorage(page)).toContain("secretwine");
  await alice.call("POST", `/groups/${HOME}/members/`, { display_name: "Cid" });
  await backOnline(page, computer);
  await expect(waiting(page)).toContainText("Not sent: Cid joined Home. Check the split.");
  await shots(page, "desktop-refused");
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByRole("button", { name: "Sign out and delete it" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.waitForLoadState("networkidle");
  const after = await dumpStorage(page);
  for (const mark of ["secretwine", "Alice", "a@example.com", "Cid"]) expect(after).not.toContain(mark);
});
