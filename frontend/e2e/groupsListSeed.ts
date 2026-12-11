// Ticket 056: helpers shared by the phone and desktop groups-list specs (`--with-group-list`).
import type { Page } from "@playwright/test";

import { apiCall, generalCategoryId } from "./helpers";

export interface Row {
  id: number;
  name: string;
  section: string;
}

export async function groupId(page: Page, name: string): Promise<number> {
  const rows = (await apiCall(page, "GET", "/groups/")) as Row[];
  return rows.find((g) => g.name === name)!.id;
}

/** A shared expense in an old settled trip: dated in its own year, so only the open balance
 *  (not recent activity) can move it to Active. */
export async function openBalanceIn(page: Page, name: string, date: string) {
  const id = await groupId(page, name);
  const detail = (await apiCall(page, "GET", `/groups/${id}/`)) as { my_member_id: number };
  await apiCall(page, "POST", `/groups/${id}/expenses/`, {
    description: "Forgotten taxi",
    amount_cents: 2400,
    date,
    category: await generalCategoryId(page),
    payer_member: detail.my_member_id,
    preset: "half",
  });
}
