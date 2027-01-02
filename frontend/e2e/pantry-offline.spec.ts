import { expect, test } from "./fixtures";
import { HOME, resetFixture } from "./helpers";
import { Device, openOnline, Server } from "./offline";
import { packs, quick } from "./pantry";
import { basket, line } from "./shopping";

// Ticket 094: a device of its own behind a proxy, as in 073 and 093; see offline.ts.
let phone: Device;
let alice: Server;

test.beforeEach(async () => {
  resetFixture("--with-pantry");
  phone = new Device();
  await phone.line.up();
  alice = await Server.as("a@example.com");
});
test.afterEach(async () => {
  await phone.throwAway();
  await alice.close();
});

const names = async (path: string) => (await alice.call<{ items: { name: string }[] }>("GET", `/groups/${HOME}/${path}/`)).items.map((r) => r.name).sort();

test("test_finish_and_used_up_offline_arrive_once", async () => {
  test.setTimeout(120_000);
  let page = await phone.open();
  // Only the group was opened, never the list or the pantry.
  await openOnline(page);
  await page.waitForLoadState("networkidle");
  const before = await names("pantry");

  await phone.line.down();
  await page.goto(`/g/${HOME}/shopping`);
  await line(page, "Milk, 2 l").click();
  await line(page, "Washing powder").click();
  await expect(basket(page).getByRole("checkbox")).toHaveCount(2);
  await page.getByRole("button", { name: "Finish shopping" }).click();
  await page.getByRole("button", { name: "Finish", exact: true }).click();
  await expect(basket(page)).toHaveCount(0);
  await page.getByRole("button", { name: "At home" }).click();
  await quick(page, "Butter", "used up").click();
  await page.getByRole("button", { name: "Put on the list" }).click();

  const allIsShown = async () => {
    await expect(packs(page, "Milk")).toHaveCount(1);
    await expect(packs(page, "Washing powder")).toHaveCount(0);
    await expect(packs(page, "Butter")).toHaveCount(0);
    await expect(page.getByTestId("shopping-waits")).toContainText("5 changes wait to be sent.");
  };
  await allIsShown();
  await phone.close();
  page = await phone.open();
  await page.goto(`/g/${HOME}/pantry`);
  await allIsShown();
  expect(await names("pantry")).toEqual(before);

  // The server carries them out, and the answer gets lost on the way.
  const seen = phone.line.seen.length;
  phone.line.break({ method: "POST", path: /\/shopping\/changes\//, act: "lose the answer" });
  await phone.line.up();
  const after = [...before.filter((n) => n !== "Butter"), "Milk"].sort();
  await expect.poll(() => names("pantry"), { timeout: 45_000 }).toEqual(after);
  phone.line.heal();
  await expect(page.getByTestId("shopping-waits")).toHaveCount(0, { timeout: 60_000 });
  expect(phone.line.seen.slice(seen).filter((s) => s.startsWith("POST") && s.includes("/shopping/changes/")).length).toBeGreaterThan(1);

  expect(await names("pantry")).toEqual(after);
  expect((await names("shopping")).filter((n) => ["Butter", "Milk", "Washing powder"].includes(n))).toEqual(["Butter"]);
  await expect(packs(page, "Milk")).toHaveCount(1);
});
