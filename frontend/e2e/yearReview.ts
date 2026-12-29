// Shared by the phone and desktop specs of ticket 065. Seed: `e2e_reset --with-year-review`.
import { execFileSync } from "node:child_process";
import path from "node:path";

import { expect, type Page } from "@playwright/test";

import { apiCall, HOME } from "./helpers";

export const REVIEW = `/g/${HOME}/insights/year?scope=home`;
/** Alice's and Bea's profile ids in the fixture. */
export const BEA = 2;

export async function openReview(page: Page, query = "&year=2025") {
  await page.goto(`${REVIEW}${query}`);
  await expect(page.getByTestId("review-headline")).toBeVisible();
}

/** Runs before the app: records every string put on a canvas, and makes `window.print` a no-op,
 *  so the print view stays mounted for `page.pdf()` (which itself prints, but fires neither). */
export async function recordExports(page: Page) {
  await page.addInitScript(() => {
    const w = window as unknown as { drawn: string[]; printed: number };
    w.drawn = [];
    w.printed = 0;
    const proto = CanvasRenderingContext2D.prototype;
    for (const name of ["fillText", "strokeText"] as const) {
      const real = proto[name];
      proto[name] = function (this: CanvasRenderingContext2D, text: string, ...rest: [number, number]) {
        w.drawn.push(text);
        return real.call(this, text, ...rest);
      };
    }
    window.print = () => {
      w.printed += 1;
    };
  });
}

export type Exported = { image: string; file: string; pdf: string; html: string; title: string };

/** Shares the open review through the real buttons and reads what left the page. */
export async function exportReview(page: Page, choice: "Only percentages" | "With amounts", ...more: string[]): Promise<Exported> {
  await page.getByRole("button", { name: "Share", exact: true }).click();
  for (const name of [choice, ...more]) await page.getByRole("button", { name }).click();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Save as image" }).click();
  const file = (await download).suggestedFilename();
  const image = (await page.evaluate(() => (window as unknown as { drawn: string[] }).drawn)).join("\n");
  await page.getByRole("button", { name: "Print or save as PDF" }).click();
  await expect(page.getByTestId("review-print")).toBeAttached();
  const title = await page.title();
  const html = await page.getByTestId("review-print").evaluate((e) => e.outerHTML);
  // The real PDF, read back with pdftotext (poppler-utils). Without the tool this throws: the
  // check must fail, never pass unread.
  const pdf = execFileSync("pdftotext", ["-layout", "-", "-"], { input: await page.pdf({ printBackground: true }), encoding: "utf8" });
  await page.evaluate(() => window.dispatchEvent(new Event("afterprint")));
  await expect(page.getByTestId("review-print")).toHaveCount(0);
  return { image, file, pdf, html, title };
}

/** Every `*_cents` value of an API answer, at any depth. */
export function centsOf(value: unknown, key = ""): number[] {
  if (Array.isArray(value)) return value.flatMap((v) => centsOf(v, key));
  if (value && typeof value === "object") return Object.entries(value).flatMap(([k, v]) => centsOf(v, k));
  return typeof value === "number" && /(^|_)cents$/.test(key) ? [Math.abs(value)] : [];
}

const PLAIN_FROM = 10_000;
/** The ways an amount could be written. Plain cents only from 10000 up: "5" is also 5 % or 5 days. */
export function writings(cents: number): string[] {
  const [whole, frac] = [String(Math.floor(cents / 100)), String(cents % 100).padStart(2, "0")];
  const grouped = (sep: string) => whole.replace(/\B(?=(\d{3})+$)/g, sep);
  const compact = Number(whole) >= 1000 ? [`${Math.trunc(Number(whole) / 100) / 10}k`] : [];
  return [`${grouped(",")}.${frac}`, `${whole}.${frac}`, `${grouped(".")},${frac}`, `${whole},${frac}`, ...compact, ...(cents >= PLAIN_FROM ? [String(cents)] : [])];
}

/** The amounts found in a text: the known ones in every writing, and anything with two decimals. */
export function amountsIn(text: string, known: number[]): string[] {
  const found = known.flatMap(writings).filter((w) => new RegExp(`(?<![\\d.,])${w.replace(/\./g, "\\.")}(?![\\d%]|[.,]\\d)`).test(text));
  return [...new Set([...found, ...(text.match(/\d[.,]\d{2}(?![\d])/g) ?? [])])];
}

export const SECTIONS = ["Month by month", "Where it went", "Compared with 2024", "Per person", "Trips", "Top shops by money", "Top shops by visits", "Subscriptions and recurring", "Biggest expenses"];

/** KEY (065): the same on both layouts. */
export async function checkHiddenAmounts(page: Page) {
  await openReview(page);
  const known = centsOf(await apiCall(page, "GET", "/home/analytics/year/?year=2025"));
  expect(known.filter((c) => c >= PLAIN_FROM).length).toBeGreaterThan(20); // the fixture is worth searching
  const out = await exportReview(page, "Only percentages");
  for (const where of ["image", "pdf", "html"] as const) {
    for (const title of SECTIONS) expect(out[where], `${where} has ${title}`).toContain(title);
  }
  // The app itself is not printed: the person filter is on both layouts, never in the print view.
  expect(out.pdf).not.toContain("Everyone");
  expect(out.image).toContain("Gift …");
  for (const where of ["image", "pdf", "html", "file", "title"] as const) expect(amountsIn(out[where], known), where).toEqual([]);
}

/** Its companion: the same readers do see amounts when they are there. */
export async function checkShownAmounts(page: Page) {
  await openReview(page);
  const report = (await apiCall(page, "GET", "/home/analytics/year/?year=2025")) as { total_cents: number };
  const [total] = writings(report.total_cents);
  const out = await exportReview(page, "With amounts");
  for (const where of ["image", "pdf", "html"] as const) {
    expect(out[where], where).toContain(total);
    expect(amountsIn(out[where], centsOf(report)).length, where).toBeGreaterThan(20);
  }
}

/** The four states of the ticket. Hidden amounts are shown as the print view on screen. */
export async function reviewShots(page: Page, layout: "phone" | "desktop") {
  const save = async (name: string) => {
    await page.mouse.move(0, 0);
    await page.waitForLoadState("networkidle");
    if (layout === "phone") await page.addStyleTag({ content: "nav { position: static !important; }" });
    for (const mode of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme: mode });
      await page.screenshot({ path: path.resolve(process.cwd(), `../docs/screenshots/065/${layout}-${name}-${mode}.png`), fullPage: true });
    }
    await page.emulateMedia({ colorScheme: "light" });
  };
  await openReview(page);
  await save("full-year");
  await openReview(page, `&year=${new Date().getFullYear()}`);
  await save("running-year");
  await openReview(page, "&year=2023");
  await save("first-year");
  await openReview(page);
  await page.getByRole("button", { name: "Share", exact: true }).click();
  await save("share-choice");
  await page.getByRole("button", { name: "Print or save as PDF" }).click();
  await page.addStyleTag({ content: "body > :not(.review-print) { display: none !important; } .review-print { display: block !important; padding: 16px; } .review-print > * + * { margin-top: 16px; }" });
  await save("hidden-amounts");
}

const LIMIT_MS = 2000;
/** 5,000 expenses over Home and 8 linked trips (two foreign): navigation → last section. */
export async function checkSpeed(page: Page) {
  const groups = (await apiCall(page, "GET", "/groups/")) as { id: number; name: string }[];
  const trip = groups.find((g) => g.name === "Trip 1")!.id;
  for (const [name, url] of [
    ["Home", `${REVIEW}&year=2025`],
    ["group", `/g/${HOME}/insights/year?scope=group&year=2025`],
    ["trip", `/g/${trip}/insights/year?scope=group&year=2025`],
  ]) {
    const start = Date.now();
    await page.goto(url);
    await expect(page.getByTestId("review-expenses")).toBeVisible();
    const took = Date.now() - start;
    console.log(`065 speed: ${name} ${took} ms`);
    expect(took, name).toBeLessThan(LIMIT_MS);
  }
}
