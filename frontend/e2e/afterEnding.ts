// Ticket 076: Alice's "Flat" with Bea, who has an account and a browser of her own.
import type { Browser, Page } from "@playwright/test";

import { apiCall, categoryId, loginAs, loginAsFixtureUser, resetFixture, today } from "./helpers";

export interface Flat {
  id: number;
  token: string;
  ids: Record<string, number>;
  bea: Page;
}

/** A dinner of 24.00 that Alice paid for both: Bea owes 12.00. */
export async function flatWithBea(page: Page, browser: Browser, viewport: { width: number; height: number }): Promise<Flat> {
  resetFixture();
  await loginAsFixtureUser(page);
  const { id, share_token } = (await apiCall(page, "POST", "/groups/", { name: "Flat", currency: "EUR", as_main: false })) as { id: number; share_token: string };
  const bea = await (await browser.newContext({ viewport })).newPage();
  await loginAs(bea, "b@example.com");
  await apiCall(bea, "POST", `/join/${share_token}/`, { display_name: "Bea" });
  const { members } = (await apiCall(page, "GET", `/groups/${id}/`)) as { members: { id: number; display_name: string }[] };
  const ids = Object.fromEntries(members.map((m) => [m.display_name, m.id]));
  await apiCall(page, "POST", `/groups/${id}/expenses/`, { description: "Dinner", amount_cents: 2400, date: today(), category: await categoryId(page, "General"), payer_member: ids.Alice, preset: "equal" });
  return { id, token: share_token, ids, bea };
}

export async function rulePaidBy(page: Page, flat: Flat, name: string) {
  await apiCall(page, "POST", `/groups/${flat.id}/recurring/`, {
    description: "Rent",
    amount_cents: 90000,
    payer: flat.ids[name],
    split_type: "equal",
    split_params: {},
    category: await categoryId(page, "General"),
    frequency: "monthly",
    day_of_month: 1,
    start_date: "2030-01-01",
  });
}

export const token = (url: string) => url.trim().split("/join/")[1];
