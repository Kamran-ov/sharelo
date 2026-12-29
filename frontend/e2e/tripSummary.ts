// Shared by the phone and desktop specs of ticket 082. Seed: `e2e_reset --with-finished-trip`
// (backend/ledger/management/trip_seed.py), dates relative to today.
import path from "node:path";

import { expect, type Page } from "@playwright/test";

import { apiCall } from "./helpers";
import { spend, tripId, type Layout } from "./trip";
import { amountsIn, centsOf, exportReview, writings } from "./yearReview";

export const ROME = "Bea and Alice in Rome";
const SECTIONS = ["Before and during", "Where it went", "Per person", "Most expensive day", "Biggest expenses"];
/** The other members, and Carla, who is not in the group but in a description. */
const NAMES = /\b(bea|carl|carla|dan)\b/i;

type Summary = { total_cents: number; from: string; to: string; people: { person: number; spent_cents: number }[] };
export const summaryOf = (page: Page, id: number) => apiCall(page, "GET", `/groups/${id}/trip/summary/`) as Promise<Summary>;

export async function openSummary(page: Page, id: number) {
  await page.goto(`/g/${id}/trip`);
  await expect(page.getByTestId("review-headline")).toBeVisible();
}

/** KEY 2: nothing hidden is in the picture, the PDF, the print view, the file name or the title. */
export async function checkEverythingHidden(page: Page) {
  const id = await tripId(page, ROME);
  await openSummary(page, id);
  const known = centsOf(await summaryOf(page, id));
  expect(known.filter((c) => c >= 10_000).length).toBeGreaterThan(10); // the fixture is worth searching
  const out = await exportReview(page, "Only percentages", "Hide other names");
  for (const where of ["image", "pdf", "html", "file", "title"] as const) {
    expect(amountsIn(out[where], known), `amounts in ${where}`).toEqual([]);
    expect(out[where].match(NAMES)?.[0], `names in ${where}`).toBeUndefined();
  }
  // And it is the whole summary that was searched, not an empty page.
  for (const where of ["image", "pdf", "html"] as const) {
    for (const title of SECTIONS) expect(out[where], `${where} has ${title}`).toContain(title);
    expect(out[where], where).toContain("Person 1");
    expect(out[where], where).toContain("Alice"); // mine stays
    expect(out[where], where).toContain("Dining out"); // instead of "Dinner with Carla"
  }
  expect(out.title).toBe("Trip summary – … and Alice in Rome");
}

/** Its companion: the same readers do see amounts and names when they are there. */
export async function checkEverythingShown(page: Page) {
  const id = await tripId(page, ROME);
  await openSummary(page, id);
  const report = await summaryOf(page, id);
  const out = await exportReview(page, "With amounts", "Show names");
  for (const where of ["image", "pdf", "html"] as const) {
    expect(out[where], where).toContain(writings(report.total_cents)[0]);
    expect(amountsIn(out[where], centsOf(report)).length, where).toBeGreaterThan(10);
    for (const name of ["Bea", "Carl", "Dinner with Carla", "Gift 50.00 for Bea"]) expect(out[where], `${where} has ${name}`).toContain(name);
  }
  expect(out.file).toContain("bea-and-alice-in-rome");
}

/** The card → the summary → everybody pays → Settled; a late expense → Active, with a new total. */
export async function checkJourney(page: Page) {
  const id = await tripId(page, ROME);
  await page.goto(`/g/${id}/expenses`);
  const card = page.getByTestId("trip-finished");
  await expect(card).toContainText("Trip finished");
  await card.getByRole("link", { name: "Trip summary" }).click();
  await expect(page.getByTestId("review-headline")).toContainText("The trip cost 1,011.00 EUR, 101.10 a day.");
  await expect(page.getByTestId("review-headline")).toContainText("33.70 per person per day. 11.00 (1%) over the budget of 1,000.00.");
  await expect(page.getByTestId("review-people")).toContainText("Dan has no share in any expense and is not counted.");
  await expect(page.getByTestId("summary-own-budget")).toContainText("500.00 planned, 488.84 spent: 11.16 under");

  const section = async (open: boolean) => {
    await page.goto("/groups");
    await expect(page.getByRole("region", { name: "Active" })).toBeVisible();
    if (open) await page.getByRole("region", { name: "Settled" }).getByRole("button", { name: /^Settled/ }).click();
    return page.locator(`[data-testid=group-row][data-group="${ROME}"]`);
  };
  await expect(await section(false)).toHaveAttribute("data-section", "active");
  const { transfers } = (await apiCall(page, "GET", `/groups/${id}/balances/`)) as { transfers: { from_member: number; to_member: number; amount_cents: number }[] };
  expect(transfers).toHaveLength(2);
  for (const t of transfers) await apiCall(page, "POST", `/groups/${id}/settlements/`, { from_member: t.from_member, to_member: t.to_member, amount_cents: t.amount_cents, date: (await summaryOf(page, id)).to });
  await expect(await section(true)).toHaveAttribute("data-section", "settled");
  await openSummary(page, id);
  await expect(page.getByTestId("trip-settled")).toHaveText("Everyone is settled");

  await spend(page, id, { description: "Late fine", amount_cents: 4000 });
  await expect(await section(false)).toHaveAttribute("data-section", "active");
  await openSummary(page, id);
  await expect(page.getByTestId("review-headline")).toContainText("The trip cost 1,051.00 EUR, 105.10 a day.");
  await expect(page.getByRole("link", { name: "Settle up" })).toBeVisible();

  // The way to the add form, and dismissing for good on this device.
  await page.goto(`/g/${id}/expenses`);
  await card.getByRole("button", { name: "Add missing expenses" }).click();
  await expect(page.getByRole("dialog", { name: /^(Add|New) expense$/ })).toBeVisible();
  await page.goto(`/g/${id}/expenses`);
  await card.getByRole("button", { name: "Dismiss" }).click();
  await expect(card).toHaveCount(0);
  const answered = page.waitForResponse((r) => r.url().endsWith(`/api/groups/${id}/trip/`));
  await page.reload();
  await answered;
  await expect(page.getByText("Souvenirs").first()).toBeVisible();
  await expect(card).toHaveCount(0);
}

/** A trip with nothing set is offered as finished; a running one keeps its card and has no figures. */
export async function checkOtherTrips(page: Page) {
  await page.goto(`/g/${await tripId(page, "Old weekend")}/expenses`);
  await expect(page.getByTestId("trip-finished")).toContainText("The last expense was 14 days ago or more.");
  const bali = await tripId(page, "Bali");
  await page.goto(`/g/${bali}/expenses`);
  await expect(page.getByTestId("trip-card")).toBeVisible();
  await expect(page.getByTestId("trip-finished")).toHaveCount(0);
  await page.goto(`/g/${bali}/trip`);
  await expect(page.getByTestId("summary-not-yet")).toContainText("The summary comes on");
}

export async function checkCompare(page: Page, layout: Layout) {
  await page.goto("/groups");
  await page.getByRole("link", { name: "Compare trips" }).click();
  await expect(page.getByTestId("trips-open")).toHaveText("Not finished yet: Bali");
  const names = () =>
    layout === "desktop"
      ? page.getByRole("table", { name: "Trips" }).locator("tr[data-row] td:first-child").allInnerTexts()
      : page.getByTestId("trip-row").evaluateAll((rows) => rows.map((r) => (r as HTMLElement).dataset.trip));
  expect(await names()).toEqual([ROME, "Old weekend", "New York"]);
  await expect(page.getByText("≈ 400.00 EUR")).toBeVisible();
  if (layout === "desktop") await page.getByRole("button", { name: /^Total/ }).click();
  else {
    await page.getByRole("combobox", { name: "Sort by" }).selectOption({ label: "Total" });
    await page.getByRole("button", { name: "Descending" }).click();
  }
  // In one currency: 100.00, 440.00 USD ≈ 400.00, 1,011.00.
  await expect.poll(names).toEqual(["Old weekend", "New York", ROME]);
  await page.reload();
  await expect.poll(names).toEqual(["Old weekend", "New York", ROME]);
  await (layout === "desktop" ? page.getByRole("table", { name: "Trips" }) : page.getByRole("main")).getByText(ROME).click();
  await expect(page.getByTestId("review-headline")).toContainText("33.70 per person per day");
}

export async function summaryShots(page: Page, layout: Layout) {
  const save = async (name: string, fullPage = true) => {
    await page.waitForLoadState("networkidle");
    if (layout === "phone") await page.addStyleTag({ content: "nav { position: static !important; }" });
    for (const scheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      await page.screenshot({ path: path.resolve(process.cwd(), `../docs/screenshots/082/${layout}-${name}-${scheme}.png`), fullPage });
    }
    await page.emulateMedia({ colorScheme: "light" });
  };
  const id = await tripId(page, ROME);
  await page.goto(`/g/${id}/expenses`);
  await expect(page.getByTestId("trip-finished")).toBeVisible();
  await expect(page.getByRole("link", { name: "Settle up" })).toBeVisible();
  await save("card", false);
  await page.goto("/trips");
  await expect(page.getByTestId("trips-open")).toBeVisible();
  await save("compare");
  await openSummary(page, id);
  await save("summary");
  await page.getByRole("button", { name: "Share", exact: true }).click();
  await save("share", false);
  await page.getByRole("button", { name: "Print or save as PDF" }).click();
  await page.addStyleTag({ content: "body > :not(.review-print) { display: none !important; } .review-print { display: block !important; padding: 16px; } .review-print > * + * { margin-top: 16px; }" });
  await save("hidden");
}
