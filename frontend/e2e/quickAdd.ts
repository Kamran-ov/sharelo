import path from "node:path";

import { expect, type Page } from "@playwright/test";

import { apiCall, categoryId, HOME, ROME_TOKEN, romeMembers, seedExpense } from "./helpers";

/** Ticket 069, shared by the phone and the desktop spec. */
export const BEA = 2;
const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/069");

export interface Row {
  id: number;
  description: string;
  amount_cents: number;
  category: number;
  date: string;
  payers: { member: number; paid_cents: number }[];
  splits: { member: number; owed_cents: number }[];
}

export async function rows(page: Page, group = HOME): Promise<Row[]> {
  return ((await apiCall(page, "GET", `/groups/${group}/expenses/`)) as { results: Row[] }).results;
}

/** Mercato, in Groceries, 70/30: neither the start category (a newer Taxi) nor its default split. */
export async function seedMercato(page: Page) {
  await seedExpense(page, { description: "Mercato", category: await categoryId(page, "Groceries"), date: "2026-01-05", preset: "percentage", params: { percent_payer: 70 } });
  await seedExpense(page, { description: "Taxi" });
}

export async function net(page: Page): Promise<Record<number, number>> {
  const body = (await apiCall(page, "GET", `/groups/${HOME}/balances/`)) as { members: { member_id: number; net: number }[] };
  return Object.fromEntries(body.members.map((m) => [m.member_id, m.net]));
}

/** The Rome trip with the signed-in fixture user in it and at least three people. */
export async function joinRome(page: Page) {
  await apiCall(page, "POST", `/join/${ROME_TOKEN}/`, { display_name: "Alice" });
  const { id } = await romeMembers(page);
  await apiCall(page, "POST", `/groups/${id}/members/`, { display_name: "Cid" });
  return romeMembers(page);
}

/** Taps Undo and waits for the server's answer. Reading balances while the delete is being written
 *  can answer 400 `balance_drift` (ticket 078); the app itself reads them only afterwards. */
export async function undo(page: Page) {
  const gone = page.waitForResponse((r) => r.request().method() === "DELETE" && r.url().includes("/expenses/"));
  await page.getByRole("button", { name: "Undo" }).click();
  expect((await gone).status()).toBe(204);
}

/** Every `click` the page gets from now on, across page loads (a tap and Enter on a button both count). */
export async function countTaps(page: Page) {
  let taps = 0;
  await page.exposeFunction("countTap", () => void taps++);
  await page.addInitScript(() => document.addEventListener("click", () => void (window as unknown as { countTap: () => void }).countTap(), true));
  return () => taps;
}

/** Counts the POSTs that reach the server, each held for `ms`. */
export async function slowSaves(page: Page, ms: number) {
  let sent = 0;
  await page.route("**/api/groups/*/expenses/", async (route) => {
    if (route.request().method() === "POST") {
      sent++;
      await new Promise((r) => setTimeout(r, ms));
    }
    await route.continue();
  });
  return () => sent;
}

/** One picture in light and one in dark. */
export async function shots(page: Page, name: string) {
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    await page.screenshot({ path: path.join(SHOTS, `${name}-${colorScheme}.png`) });
  }
  await page.emulateMedia({ colorScheme: "light" });
}
