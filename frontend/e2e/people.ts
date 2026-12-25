// Shared by the phone and desktop specs of ticket 063.
import path from "node:path";

import { expect, type Page } from "@playwright/test";

import { apiCall, HOME, loginAsFixtureUser } from "./helpers";

export const NOV = "view=month&period=2026-11";

export async function openPeople(page: Page, group: number, query: string, signIn = true) {
  if (signIn) await loginAsFixtureUser(page);
  await page.goto(`/g/${group}/insights?${query}`);
  await expect(page.getByRole("group", { name: "Insights view" })).toBeVisible();
}

export async function lisbonId(page: Page): Promise<number> {
  const groups = (await apiCall(page, "GET", "/groups/")) as { id: number; name: string }[];
  return groups.find((g) => g.name === "Lisbon")!.id;
}

/** The five states the ticket asks to see. */
export const comparePeople = (lisbon: number): [string, string][] => [
  ["compare-two", `/g/${HOME}/insights?${NOV}&scope=home&tab=compare`],
  ["compare-three", `/g/${lisbon}/insights?${NOV}&scope=group&tab=compare`],
  ["overview-one-person", `/g/${HOME}/insights?${NOV}&scope=home&person=2`],
  ["personal-only", `/g/${HOME}/insights?${NOV}&scope=home&tab=compare&kind=personal`],
  ["empty", `/g/${HOME}/insights?view=month&period=2025-02&scope=home&tab=compare`],
];

export const peopleShots = (layout: string) => async (page: Page, name: string) => {
  await page.mouse.move(0, 0);
  await page.waitForLoadState("networkidle");
  // Full-page phone shots: the fixed bottom nav would cover the middle of the page.
  if (layout === "phone") await page.addStyleTag({ content: "nav { position: static !important; }" });
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await page.screenshot({ path: path.resolve(process.cwd(), `../docs/screenshots/063/${layout}-${name}-${mode}.png`), fullPage: layout === "phone" });
  }
  await page.emulateMedia({ colorScheme: "light" });
};
