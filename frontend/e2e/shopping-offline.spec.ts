import { expect, test } from "./fixtures";
import { HOME, resetFixture } from "./helpers";
import { Device, openOnline, Server } from "./offline";
import { addProduct, basket, line, openList, openPart, type ShoppingRow } from "./shopping";

// Ticket 093 KEY 1. A device of its own behind a proxy, as in 073; see offline.ts.
let phone: Device;
let second: Device;
let alice: Server;

test.beforeEach(async () => {
  resetFixture("--with-shopping");
  phone = new Device();
  second = new Device(1);
  await phone.line.up();
  await second.line.up();
  alice = await Server.as("a@example.com");
});
test.afterEach(async () => {
  await phone.throwAway();
  await second.throwAway();
  await alice.close();
});

const there = async () => (await alice.call<{ items: ShoppingRow[] }>("GET", `/groups/${HOME}/shopping/`)).items;
const CHANGES = /\/shopping\/changes\//;

test("test_three_ticks_and_one_added_offline_arrive_once", async () => {
  test.setTimeout(120_000);
  let page = await phone.open();
  // Only the group was opened, never the list: it has to be there in the shop all the same.
  await openOnline(page);
  await page.waitForLoadState("networkidle");

  await phone.line.down();
  await page.goto(`/g/${HOME}/shopping`);
  for (const name of ["Milk, 2 l", "Bread", "Eggs, 6 pcs"]) await line(page, name).click();
  await addProduct(page, "lemons 3");
  const fourAreShown = async () => {
    await expect(basket(page).getByRole("checkbox")).toHaveCount(3);
    await expect(openPart(page).getByRole("checkbox", { name: "lemons, 3 pcs" })).toBeVisible();
    await expect(page.getByTestId("shopping-waits")).toContainText("4 changes wait to be sent.");
  };
  await fourAreShown();

  await phone.close();
  page = await phone.open();
  await page.goto(`/g/${HOME}/shopping`);
  await fourAreShown();
  expect((await there()).filter((r) => r.ticked)).toEqual([]);

  // The server carries them out, and the answer gets lost on the way.
  const before = phone.line.seen.length;
  phone.line.break({ method: "POST", path: CHANGES, act: "lose the answer" });
  await phone.line.up();
  await expect.poll(async () => (await there()).filter((r) => r.ticked).length, { timeout: 45_000 }).toBe(3);
  // Meanwhile somebody puts the bread back. A repeat must not tick it again.
  const bread = (await there()).find((r) => r.name === "Bread")!;
  const mine = (await alice.call<{ my_member_id: number }>("GET", `/groups/${HOME}/`)).my_member_id;
  await alice.call("POST", `/groups/${HOME}/shopping/changes/`, { member: mine, changes: [{ id: "00000000-0000-4000-8000-000000000001", type: "untick", items: [bread.uid] }] });
  phone.line.heal();
  await expect(page.getByTestId("shopping-waits")).toHaveCount(0, { timeout: 60_000 });
  const sent = phone.line.seen.slice(before).filter((s) => s.startsWith("POST") && CHANGES.test(s)).length;
  expect(sent).toBeGreaterThan(1); // it really was repeated

  const rows = await there();
  expect(rows.filter((r) => r.ticked).map((r) => r.name).sort()).toEqual(["Eggs", "Milk"]);
  expect(rows.filter((r) => r.name === "lemons").map((r) => r.amount_milli)).toEqual([3000]);
  expect(rows).toHaveLength(7);

  const other = await second.open();
  await openOnline(other);
  await other.goto(`/g/${HOME}/shopping`);
  for (const p of [page, other]) {
    await expect(basket(p).getByRole("checkbox")).toHaveCount(2, { timeout: 10_000 });
    await expect(openPart(p).getByRole("checkbox", { name: "lemons, 3 pcs" })).toBeVisible();
    await expect(openPart(p).getByRole("checkbox", { name: "Bread" })).toBeVisible();
  }
});

test("test_a_tick_that_was_sent_is_still_ticked_when_the_app_opens_offline", async () => {
  test.setTimeout(90_000);
  let page = await phone.open();
  await openOnline(page);
  await openList(page);
  await line(page, "Bread").click();
  await expect.poll(async () => (await there()).filter((r) => r.ticked).length).toBe(1);
  await expect(basket(page).getByRole("checkbox", { name: "Bread" })).toBeChecked();
  await phone.line.down(); // before the list was asked for again
  await phone.close();
  page = await phone.open();
  await page.goto(`/g/${HOME}/shopping`);
  await expect(basket(page).getByRole("checkbox", { name: "Bread" })).toBeChecked();
});
