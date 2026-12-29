import type { Page } from "@playwright/test";

import { expect, test } from "./fixtures";
import { HOME, resetFixture, today } from "./helpers";
import { addByLine, appIsKept, backOnline, Device, deviceSpeed, dumpStorage, openOnline, Server, shots, slowDevice, waiting } from "./offline";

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

// ---- 087: what the form says is saved, is stored ----

for (const line of ["offline", "online"] as const)
  test(`test_the_form_closes_only_after_the_expense_is_on_the_device (${line})`, async () => {
    test.setTimeout(90_000);
    const page = await phone.open();
    await slowDevice(page, 300);
    await openOnline(page);
    let answer!: () => void;
    if (line === "offline") await phone.line.down();
    else phone.line.break({ ...POST, act: { hold: new Promise<void>((r) => (answer = r)) } });
    for (const text of ["12.50 mercato", "8 bakery", "5 ice cream"]) {
      await addByLine(page, text);
      await page.goto(`/g/${HOME}/expenses`); // the form is gone, and so is the page
    }
    await expect(waiting(page)).toHaveCount(3);
    expect(await alice.rows()).toHaveLength(0);
    if (line === "offline") await backOnline(page, phone);
    else {
      phone.line.heal();
      answer();
    }
    await expect(waiting(page)).toHaveCount(0, { timeout: 45_000 });
    expect((await alice.rows()).map((r) => r.description).sort()).toEqual(["bakery", "ice cream", "mercato"]);
  });

test("test_a_slow_device_still_saves_once_and_one_that_never_answers_says_so", async () => {
  test.setTimeout(90_000);
  const page = await phone.open();
  await slowDevice(page, 4_000);
  await openOnline(page);
  await phone.line.down();
  await addByLine(page, "12.50 mercato");
  await expect(waiting(page)).toHaveCount(1);

  await deviceSpeed(page, 60_000);
  await page.getByRole("button", { name: "Add expense" }).click();
  const form = page.getByRole("dialog", { name: "New expense" });
  await page.getByLabel("In one line").fill("5 ice cream");
  const save = form.getByRole("button", { name: "Save", exact: true });
  await save.click();
  await expect(form.getByText("this browser cannot keep expenses offline", { exact: false })).toBeVisible({ timeout: 10_000 });
  await expect(page.getByLabel("In one line")).toHaveValue("5 ice cream");
  await shots(page, "../087/not-stored");
  await deviceSpeed(page, 0);
  await save.click();
  await expect(form).toHaveCount(0);
  await page.reload();
  await expect(waiting(page)).toHaveCount(2); // the aborted write left nothing
  await deviceSpeed(page, 0); // the page was loaded anew
  await backOnline(page, phone);
  await expect(waiting(page)).toHaveCount(0);
  expect((await alice.rows()).map((r) => r.description).sort()).toEqual(["ice cream", "mercato"]);
});

test("test_an_edit_in_one_tab_while_another_sends_is_not_lost", async () => {
  test.setTimeout(120_000);
  const one = await phone.open();
  await openOnline(one);
  await phone.line.down();
  await addByLine(one, "12.50 mercato");
  const two = await one.context().newPage();
  await two.goto(`/g/${HOME}/expenses`);
  await waiting(two).click();
  const form = two.getByRole("dialog", { name: "Waiting expense" });
  await form.getByLabel(/^Amount/).fill("13.50");

  let answer!: () => void;
  phone.line.break({ ...POST, act: { hold: new Promise<void>((r) => (answer = r)) } });
  await backOnline(one, phone);
  await expect.poll(() => phone.line.seen.filter((s) => s === `POST /api/groups/${HOME}/expenses/`).length).toBe(1);
  await form.getByRole("button", { name: "Save", exact: true }).click();
  await expect(form).toHaveCount(0);
  phone.line.heal();
  answer();
  await expect.poll(async () => (await alice.rows()).map((r) => r.amount_cents), { timeout: 45_000 }).toEqual([1350]);
  await expect(waiting(one)).toHaveCount(0, { timeout: 45_000 });
  await expect(waiting(two)).toHaveCount(0);
  expect((await alice.rows()).map((r) => r.amount_cents)).toEqual([1350]);
});

async function general(): Promise<number> {
  const tree = await alice.call<{ children: { id: number; name: string }[] }[]>("GET", "/categories/");
  return tree.flatMap((p) => p.children).find((k) => k.name === "General")!.id;
}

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

test("test_after_sign_out_nothing_is_left_with_an_answer_still_on_its_way", async () => {
  const page = await phone.open();
  await openMarked(page);
  let letGo!: () => void;
  phone.line.break({ method: "GET", path: /balances|expenses/, act: { hold: new Promise<void>((r) => (letGo = r)) } });
  await page.goto("/groups");
  // Asked for by the page that is left behind; the answer comes after the clean-up.
  await page.getByText("Home", { exact: true }).first().click();
  await expect(page).toHaveURL(/\/expenses$/);
  await page.getByRole("link", { name: "Groups" }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
  letGo();
  await page.waitForLoadState("networkidle");
  expect(found(await dumpStorage(page))).toEqual([]);
});

test("test_after_deleting_the_account_no_expense_data_is_in_browser_storage", async () => {
  const page = await phone.open();
  await openMarked(page);
  expect(found(await dumpStorage(page)).length).toBeGreaterThan(3);
  await page.goto("/account");
  await page.getByRole("button", { name: "Delete my account" }).first().click();
  await page.getByTestId("delete-word-input").fill("delete");
  await page.getByTestId("delete-password-input").fill("password1234");
  await page.getByTestId("delete-confirm").click();
  await expect(page).toHaveURL(/\/login$/);
  await page.waitForLoadState("networkidle");
  expect(found(await dumpStorage(page))).toEqual([]);
});

test("test_after_a_guest_signs_out_no_expense_data_is_in_browser_storage", async () => {
  const page = await phone.open();
  await page.goto("/join/e2e-rome-token");
  await page.getByRole("button", { name: "Join" }).waitFor();
  await page.waitForLoadState("networkidle");
  const joined = await page.evaluate(async () => {
    const token = /csrftoken=([^;]+)/.exec(document.cookie)![1];
    const r = await fetch("/api/join/e2e-rome-token/", { method: "POST", headers: { "Content-Type": "application/json", "X-CSRFToken": token }, body: JSON.stringify({ display_name: "Secretguest" }) });
    return r.status;
  });
  expect(joined).toBeLessThan(300);
  await page.goto("/groups");
  await page.getByText("Rome trip").click();
  await appIsKept(page);
  await expect(page.getByRole("button", { name: "Add expense" })).toBeEnabled();
  await page.waitForLoadState("networkidle");
  await phone.line.down();
  await addByLine(page, "7 secretwine");
  await expect(waiting(page)).toHaveCount(1);
  expect(await dumpStorage(page)).toContain("Secretguest");
  phone.line.break({ ...POST, act: { status: 503, body: "<html>", type: "text/html" } });
  await backOnline(page, phone);
  await page.goto("/groups");
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByTestId("unsent")).toContainText("1 expense is not sent yet");
  await page.getByRole("button", { name: "Sign out anyway" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.waitForLoadState("networkidle");
  const after = await dumpStorage(page);
  for (const mark of ["Secretguest", "secretwine", "Rome trip"]) expect(after).not.toContain(mark);
});

// ---- refused, moved, changed ----

/** Ann (Alice) in a trip that Bea made and can end her access to. */
async function inRome() {
  const bea = await Server.as("b@example.com");
  await alice.call("POST", "/join/e2e-rome-token/", { display_name: "Alice" });
  const list = await alice.call<{ id: number; name: string }[]>("GET", "/groups/");
  const rome = list.find((g) => g.name === "Rome trip")!.id;
  const { my_member_id: me } = await alice.call<{ my_member_id: number }>("GET", `/groups/${rome}/`);
  return { bea, rome, end: () => bea.call("POST", `/groups/${rome}/members/${me}/end-access`) };
}

test("test_removed_from_the_group_while_offline_keeps_the_entry_with_a_reason", async () => {
  const { bea, rome, end } = await inRome();
  const page = await phone.open();
  await openOnline(page, HOME);
  await page.goto(`/g/${rome}/expenses`);
  await expect(page.getByRole("button", { name: "Add expense" })).toBeEnabled();
  await page.waitForLoadState("networkidle");
  await phone.line.down();
  await addByLine(page, "30 dinner");
  await addByLine(page, "5 ice cream");
  await page.goto(`/g/${HOME}/expenses`);
  await addByLine(page, "4 milk");
  await end();
  await backOnline(page, phone);
  await expect(waiting(page)).toHaveCount(0); // Home's row is sent normally
  expect((await alice.rows()).map((r) => r.description)).toEqual(["milk"]);

  await page.goto("/groups");
  await expect(page.getByTestId("waiting-summary")).toHaveText("2 expenses not sent");
  await page.getByTestId("waiting-summary").click();
  const dinner = waiting(page).filter({ hasText: "dinner" });
  await expect(dinner).toContainText("Not sent: You no longer have access to Rome trip.");
  await page.reload();
  await page.getByTestId("waiting-summary").click();
  await shots(page, "refused");

  await dinner.click();
  await expect(page.getByLabel("Group", { exact: true })).toHaveValue(String(HOME));
  await expect(page.getByTestId("may-be-there")).toHaveCount(0); // it was never sent
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(dinner).toHaveCount(0);
  expect((await alice.rows()).map((r) => [r.description, r.amount_cents])).toContainEqual(["dinner", 3000]);

  await waiting(page).filter({ hasText: "ice cream" }).click();
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await page.getByRole("button", { name: "Delete for good" }).click();
  await expect(waiting(page)).toHaveCount(0);
  expect(await bea.rows(rome)).toHaveLength(0);
  await bea.close();
});

for (const arrived of [true, false])
  test(`test_fix_into_another_group_after_a_lost_answer (first request arrived: ${arrived})`, async () => {
    const { bea, rome, end } = await inRome();
    const page = await phone.open();
    await openOnline(page, HOME);
    await page.goto(`/g/${rome}/expenses`);
    await expect(page.getByRole("button", { name: "Add expense" })).toBeEnabled();
    await page.waitForLoadState("networkidle");
    if (arrived) phone.line.break({ ...POST, act: "lose the answer" });
    else await phone.line.down();
    await addByLine(page, "30 dinner");
    await expect(waiting(page)).toHaveCount(1);
    await phone.line.down();
    phone.line.heal();
    await end();
    await backOnline(page, phone);
    await page.goto("/groups");
    await page.getByTestId("waiting-summary").click();
    await expect(waiting(page)).toContainText("You no longer have access to Rome trip.");
    await waiting(page).click();
    await expect(page.getByTestId("may-be-there")).toHaveCount(arrived ? 1 : 0);
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(waiting(page)).toHaveCount(0);
    expect(await alice.rows()).toHaveLength(1);
    expect(await bea.rows(rome)).toHaveLength(arrived ? 1 : 0);
    await bea.close();
  });

test("test_an_only_me_expense_is_sent_although_somebody_joined_meanwhile", async () => {
  const page = await phone.open();
  await openOnline(page);
  await phone.line.down();
  await page.getByRole("button", { name: "Add expense" }).click();
  await page.getByLabel("In one line").fill("3 coffee");
  await page.getByRole("button", { name: "Only me" }).click();
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(waiting(page)).toHaveCount(1);
  await alice.call("POST", `/groups/${HOME}/members/`, { display_name: "Cid" });
  await backOnline(page, phone);
  await expect(waiting(page)).toHaveCount(0);
  expect((await alice.rows()).map((r) => [r.description, r.amount_cents])).toEqual([["coffee", 300]]);
});

test("test_a_person_who_joined_meanwhile_holds_an_equal_split", async () => {
  const page = await phone.open();
  await openOnline(page);
  await phone.line.down();
  await addByLine(page, "12 pizza");
  await page.getByRole("button", { name: "Add expense" }).click();
  await page.getByLabel("In one line").fill("3 coffee");
  await page.getByRole("button", { name: "Only me" }).click();
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(waiting(page)).toHaveCount(2);
  await alice.call("POST", `/groups/${HOME}/members/`, { display_name: "Cid" });
  await backOnline(page, phone);
  await expect(waiting(page)).toHaveCount(1);
  await expect(waiting(page)).toContainText("Not sent: Cid joined Home. Check the split.");
  expect((await alice.rows()).map((r) => r.description)).toEqual(["coffee"]);
  await waiting(page).click();
  await page.getByRole("button", { name: "Split equally" }).click();
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(waiting(page)).toHaveCount(0);
  expect((await alice.rows()).map((r) => r.description).sort()).toEqual(["coffee", "pizza"]);
});

test("test_an_expired_session_keeps_the_rows_and_sends_after_signing_in", async () => {
  const page = await phone.open();
  await openOnline(page);
  await phone.line.down();
  await addByLine(page, "9 secretcake");
  await page.context().clearCookies({ name: "sessionid" });
  await backOnline(page, phone);
  await expect(page).toHaveURL(/\/login$/);
  const card = page.getByTestId("others-rows");
  await expect(card).toHaveText(/1 expense waits on this device. Sign in again to send it./);
  await expect(page.getByText("secretcake")).toHaveCount(0);

  const signIn = async (email: string) => {
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill("password1234");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/groups$/);
  };
  await signIn("b@example.com");
  await expect(card).toContainText("Sign in with the account that wrote it to send it.");
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await page.waitForLoadState("networkidle");
  await expect(page.getByText("secretcake")).toHaveCount(0);
  expect(await alice.rows()).toHaveLength(0);

  await page.context().clearCookies({ name: "sessionid" });
  await page.goto("/login");
  await signIn("a@example.com");
  await expect(card).toHaveCount(0);
  await expect(async () => expect(await alice.rows()).toHaveLength(1)).toPass();
});

// ---- the server answers, but badly ----

test("test_a_server_error_is_shown_not_hidden_as_offline", async () => {
  const page = await phone.open();
  await openOnline(page);
  phone.line.break({ method: "POST", path: POST.path, act: { status: 500, body: JSON.stringify({ code: "server_error", detail: "boom" }) } });
  await addByLine(page, "12.50 mercato");
  await expect(waiting(page)).toContainText("the server answered with an error. Tried once");
  const again = () => page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await again();
  await expect(waiting(page)).toContainText("Tried 2 times");
  await again();
  await expect(waiting(page)).toContainText("Tried 3 times");
  await expect(page.getByTestId("waiting-hint")).toHaveCount(0);
  await expect(page.getByTestId("offline-bar")).toHaveCount(0);
  phone.line.heal();
  await again();
  await expect(waiting(page)).toHaveCount(0);
  expect(await alice.rows()).toHaveLength(1);
});

test("test_a_server_that_is_down_counts_as_no_connection", async () => {
  await alice.call("POST", `/groups/${HOME}/expenses/`, { description: "Before", amount_cents: 1000, date: today(), category: await general(), payer_member: 1, preset: "half" });
  const page = await phone.open();
  await openOnline(page);
  phone.line.break({ path: /^\/api\//, act: { status: 502, body: "<html>Bad gateway</html>", type: "text/html" } });
  await page.goto(`/g/${HOME}/balances`);
  await expect(page.getByTestId("offline-bar")).toBeVisible();
  await expect(page.getByTestId("as-of")).toBeVisible();
  await expect(page.getByTestId("top-card")).toContainText("5.00");
  phone.line.heal();
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await expect(page.getByTestId("offline-bar")).toHaveCount(0);
  await expect(page.getByTestId("as-of")).toHaveCount(0);
});

test("test_offline_pages_say_what_needs_internet", async () => {
  await alice.call("POST", `/groups/${HOME}/expenses/`, { description: "Before", amount_cents: 1000, date: today(), category: await general(), payer_member: 1, preset: "half" });
  const page = await phone.open();
  await openOnline(page);
  await page.goto(`/g/${HOME}/balances`);
  await expect(page.getByTestId("top-card")).toBeVisible();
  await page.goto(`/g/${HOME}/recurring`);
  await expect(page.getByText("No recurring expenses yet.")).toBeVisible();
  await page.waitForLoadState("networkidle");
  await phone.line.down();

  await page.goto(`/g/${HOME}/recurring`);
  await expect(page.getByText("Changing recurring expenses needs internet.")).toBeVisible();
  await page.goto("/import");
  await expect(page.getByText("Importing needs internet.")).toBeVisible();
  await page.goto(`/g/${HOME}/expenses`);
  await page.getByText("Before").click();
  const form = page.getByRole("dialog", { name: "Edit expense" });
  await expect(form.getByText("This needs internet.")).toBeVisible();
  await expect(form.getByRole("button", { name: "Save" })).toBeDisabled();
  // The same form works again when the connection is back, without a reload.
  await backOnline(page, phone);
  await expect(form.getByRole("button", { name: "Save" })).toBeEnabled();
  await page.keyboard.press("Escape");
  await phone.line.down();
  await page.evaluate(() => window.dispatchEvent(new Event("offline")));
  await page.getByRole("link", { name: "Balances" }).click();
  await page.getByRole("button", { name: "Settle" }).click();
  await expect(page.getByRole("dialog").getByText("This needs internet.")).toBeVisible();
  // Never opened on this device.
  await page.goto("/g/2/expenses");
  await expect(page.getByText("Not loaded on this device yet. It needs internet.")).toBeVisible();
});

test("test_offline_screens", async () => {
  await alice.call("POST", `/groups/${HOME}/expenses/`, { description: "Rent", amount_cents: 95000, date: today(), category: await general(), payer_member: 1, preset: "half" });
  const page = await phone.open();
  await openOnline(page);
  await phone.line.down();
  await page.reload();
  await page.getByRole("button", { name: "Add expense" }).click();
  await page.getByLabel("In one line").fill("20 usd taxi");
  await expect(page.getByTestId("converted")).toContainText("Converted when it is sent, at the rate of");
  await shots(page, "offline-form");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await addByLine(page, "12.50 mercato");
  await expect(waiting(page)).toHaveCount(2);
  await expect(page.getByTestId("tap-shield")).toHaveCount(0);
  await shots(page, "waiting-list");
  await page.getByRole("link", { name: "Balances" }).click();
  await expect(page.getByTestId("as-of")).toBeVisible();
  await expect(page.getByTestId("not-counted")).toHaveText("2 waiting expenses are not counted here.");
  await expect(page.getByTestId("top-card")).toContainText("475.00");
  await shots(page, "balances-as-of");
  phone.line.break({ ...POST, act: { status: 503, body: "<html>", type: "text/html" } });
  await backOnline(page, phone);
  await page.goto("/groups");
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("dialog", { name: "Sign out" })).toContainText("2 expenses are not sent yet");
  await shots(page, "sign-out");
});
