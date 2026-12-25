import type { Browser, Page } from "@playwright/test";

import { expect } from "./fixtures";
import { apiCall } from "./helpers";

/** A group of Alice's with a guest who has it open in a browser of their own (067). */
export async function flatWithOpenGuest(page: Page, browser: Browser, name: string) {
  const flat = (await apiCall(page, "POST", "/groups/", { name: "Flat", currency: "EUR", as_main: false })) as { id: number; share_token: string };
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const guest = await context.newPage();
  await guest.goto(`/join/${flat.share_token}`);
  await guest.waitForLoadState("networkidle"); // the CSRF cookie comes with the first answer
  const joined = (await apiCall(guest, "POST", `/join/${flat.share_token}/`, { display_name: name })) as { member_id: number };
  await guest.goto(`/g/${flat.id}/expenses`);
  await expect(guest.getByRole("heading", { name: "Flat" }).first()).toBeVisible();
  return { ...flat, guest, memberId: joined.member_id };
}

export async function tokenShown(page: Page): Promise<string> {
  const url = await page.getByTestId("share-url").innerText();
  return url.trim().split("/join/")[1];
}

/** The look at a link a stranger gets, by status: the page's own words are checked once, in security.spec.ts. */
export async function lookAtLink(browser: Browser, token: string): Promise<number> {
  const context = await browser.newContext();
  const status = (await context.request.get(`/api/join/${token}/`)).status();
  await context.close();
  return status;
}
