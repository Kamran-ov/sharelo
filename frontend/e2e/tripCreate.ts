// Shared by the phone and desktop specs of ticket 091: a trip's details where the group is made.
import path from "node:path";

import { expect, type Locator, type Page } from "@playwright/test";

import { apiCall, today } from "./helpers";
import { asked, openTrip, tripId, type Layout } from "./trip";

const inDays = (n: number) => {
  const d = new Date(`${today()}T12:00:00`);
  d.setDate(d.getDate() + n);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

export async function openForm(page: Page): Promise<Locator> {
  await page.goto("/groups");
  await page.getByRole("button", { name: "New group" }).click();
  const form = page.getByRole("dialog", { name: "New group" });
  await expect(form).toBeVisible();
  return form;
}

const create = (form: Locator) => form.getByRole("button", { name: "Create group" }).click();
const names = async (page: Page) => ((await apiCall(page, "GET", "/groups/")) as { name: string }[]).map((g) => g.name);

/** Ten days from today: 1,000.00 for everyone is 100.00 a day, 432.10 for me is 43.21. */
export async function fill(form: Locator) {
  await form.getByLabel("Name").fill("Crete");
  await form.getByLabel("Group type").selectOption("Trip");
  await form.getByLabel("First day").fill(today());
  await form.getByLabel("Last day").fill(inDays(9));
  await form.getByLabel("Budget for everyone").fill("1000");
  await form.getByLabel("Budget for me").fill("432.10");
}

/** Everything is saved with the group, and the card has its figures before anybody joined. */
export async function checkCreate(page: Page) {
  const form = await openForm(page);
  await fill(form);
  await create(form);
  await expect(form).toHaveCount(0);
  const id = await tripId(page, "Crete");
  const stored = await asked(page, id);
  expect([stored.start_date, stored.end_date]).toEqual([today(), inDays(9)]);
  expect(stored.views.map((v) => [v.mine, v.budget?.amount_cents])).toEqual([
    [false, 100000],
    [true, 43210],
  ]);
  await openTrip(page, id);
  await expect(page.getByTestId("trip-headline")).toHaveText("You can still spend 43.21 EUR today");
  await page.getByRole("button", { name: "Everyone", exact: true }).click();
  await expect(page.getByTestId("trip-headline")).toHaveText("You can still spend 100.00 EUR today");
  return id;
}

/** A trip without any details: a trip, and no card. */
export async function checkPlainTrip(page: Page, layout: Layout) {
  const form = await openForm(page);
  await form.getByLabel("Name").fill("Someday");
  await form.getByLabel("Group type").selectOption("Trip");
  await create(form);
  await expect(form).toHaveCount(0);
  const id = await tripId(page, "Someday");
  expect((await asked(page, id)).views).toEqual([]);
  await page.goto(`/g/${id}/settings${layout === "desktop" ? "?section=group" : ""}`);
  await expect(page.getByTestId("trip-settings")).toContainText("No dates set");
  await expect(page.getByRole("combobox", { name: "Group type" })).toHaveValue("trip");
}

/** The last day before the first: our message at the field instead of the browser's bubble, no group, and everything typed is still there. */
export async function checkWrongDates(page: Page) {
  const before = await names(page);
  const form = await openForm(page);
  await fill(form);
  await form.getByLabel("Last day").fill(inDays(-1));
  await create(form);
  await expect(form.getByTestId("trip-field-end").getByRole("alert")).toHaveText("The trip ends before it starts.");
  expect(await names(page)).toEqual(before);
  await expect(form.getByLabel("Name")).toHaveValue("Crete");
  await expect(form.getByLabel("Budget for me")).toHaveValue("432.10");
  await form.getByLabel("Last day").fill(inDays(9));
  await expect(form.getByRole("alert")).toHaveCount(0);
  await create(form);
  await expect(form).toHaveCount(0);
  expect((await names(page)).sort()).toEqual([...before, "Crete"].sort());
}

/** Ordinary type, Trip chosen, error shown; light and dark. */
export async function createShots(page: Page, layout: Layout) {
  const form = await openForm(page);
  const shoot = async (state: string) => {
    for (const scheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      await page.screenshot({ path: path.resolve(process.cwd(), `../docs/screenshots/091/${layout}-${state}-${scheme}.png`) });
    }
  };
  await form.getByLabel("Name").fill("Flat");
  await shoot("ordinary");
  await fill(form);
  await shoot("trip");
  await form.getByLabel("Last day").fill(inDays(-1));
  await create(form);
  await expect(form.getByRole("alert")).toBeVisible();
  await shoot("error");
}
