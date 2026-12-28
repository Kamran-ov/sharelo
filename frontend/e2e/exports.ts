// Shared by the phone and desktop specs of ticket 072. Seed: `e2e_reset --with-export`.
import { execFileSync } from "node:child_process";
import { mkdtempSync } from "node:fs";
import os from "node:os";
import path from "node:path";

import { expect, type Locator, type Page } from "@playwright/test";

import { HOME } from "./helpers";

export type Layout = "phone" | "desktop";
export type Rows = Record<string, string>[];

export const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/072");

export async function shots(page: Page, name: string) {
  await page.waitForLoadState("networkidle");
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await page.screenshot({ path: path.join(SHOTS, `${name}-${mode}.png`) });
  }
  await page.emulateMedia({ colorScheme: "light" });
}

export type Choice = { file: "Excel" } | { file: "CSV"; separator: "Comma" | "Semicolon"; payments?: boolean };

/** Opens the form of the page's Export button. */
export async function openExport(page: Page, label = "Export"): Promise<Locator> {
  await page.getByRole("button", { name: label, exact: true }).click();
  const form = page.getByTestId("export-form");
  await expect(form).toBeVisible();
  return form;
}

export async function choose(form: Locator, choice: Choice) {
  await form.getByRole("button", { name: choice.file, exact: true }).click();
  if (choice.file === "CSV") {
    await form.getByRole("button", { name: new RegExp(`^${choice.separator}`) }).click();
    await form.getByRole("checkbox").setChecked(choice.payments ?? false);
  }
}

/** Exports through the real buttons and reads the file that was saved. */
export async function exportFile(page: Page, choice: Choice, label = "Export"): Promise<{ name: string; sheets: Record<string, string[][]> }> {
  const form = await openExport(page, label);
  await choose(form, choice);
  const waiting = page.waitForEvent("download");
  await form.getByRole("button", { name: "Export", exact: true }).click();
  const download = await waiting;
  const name = download.suggestedFilename();
  const file = path.join(mkdtempSync(path.join(os.tmpdir(), "export-")), name);
  await download.saveAs(file);
  await expect(form).toHaveCount(0); // closed, with a notice instead
  await expect(page.getByRole("status").filter({ hasText: `Downloaded ${name}` })).toBeVisible();
  const separator = choice.file === "CSV" && choice.separator === "Semicolon" ? ";" : ",";
  const out = execFileSync("python3", [path.resolve(process.cwd(), "e2e/read_export.py"), file, separator], { encoding: "utf8", maxBuffer: 1 << 26 });
  return { name, sheets: JSON.parse(out) as Record<string, string[][]> };
}

export function asRows([header, ...body]: string[][]): Rows {
  return body.map((cells) => Object.fromEntries(header.map((h, i) => [h, cells[i]])));
}

export const cents = (text: string) => Math.round(Number(text.replace(",", ".")) * 100);
export const sum = (rows: Rows, column: string) => rows.reduce((n, r) => n + cents(r[column]), 0);

/** Loads every page of the list and returns what each row says, in order. */
async function screenRows(page: Page, layout: Layout, count: number): Promise<string[]> {
  const rows = layout === "phone" ? page.getByTestId("expense-row") : page.getByRole("table", { name: "Expenses" }).locator("tbody tr[data-row]");
  await expect(rows.first()).toBeVisible();
  if (count > 50) await page.getByRole("button", { name: "Load more" }).click();
  await expect(rows).toHaveCount(count);
  return rows.allInnerTexts();
}

/** The count and total as the page writes them: the phone's result line, the desktop's footer. */
async function screenTotal(page: Page, layout: Layout): Promise<{ count: number; total: string }> {
  if (layout === "phone") {
    const line = await page.getByTestId("result-bar").innerText();
    const [, count, total] = /^([\d,]+) expenses? · ([\d,.]+)/.exec(line)!;
    return { count: Number(count.replace(/,/g, "")), total: total.replace(/,/g, "") };
  }
  const count = /All ([\d,]+) filtered/.exec(await page.getByTestId("footer-count").innerText())![1];
  const total = /Total ([\d,.]+)/.exec(await page.getByTestId("footer-total").innerText())![1];
  return { count: Number(count.replace(/,/g, "")), total: total.replace(/,/g, "") };
}

/** KEY (072): the file holds the rows of the list, in its order, with its count and total. */
export async function checkFileEqualsList(page: Page, layout: Layout) {
  const lists = [
    { query: "q=market&sort=amount", count: 63, amount: "Amount" },
    { query: "q=market&sort=amount&home=1", count: 65, amount: "Amount in EUR" },
  ];
  for (const { query, count, amount } of lists) {
    await page.goto(`/g/${HOME}/expenses?${query}`);
    const seen = await screenRows(page, layout, count);
    const shown = await screenTotal(page, layout);
    expect(shown.count).toBe(count);
    for (const choice of [{ file: "Excel" }, { file: "CSV", separator: "Semicolon" }] as Choice[]) {
      const { sheets } = await exportFile(page, choice);
      const rows = asRows(sheets.Expenses ?? sheets.csv);
      expect(rows, `${query} ${choice.file}`).toHaveLength(count);
      expect(sum(rows, amount), `${query} ${choice.file} total`).toBe(cents(shown.total));
      rows.forEach((r, i) => {
        const description = r.Description.replace(/^'(?==)/, ""); // the CSV's formula guard
        for (const part of [description, r.Date, r[amount].replace(",", ".")]) expect(seen[i], `row ${i + 1}`).toContain(part);
      });
    }
  }
  // Without the filter the same button gives everything, so the filter above did something.
  await page.goto(`/g/${HOME}/expenses`);
  const all = await exportFile(page, { file: "Excel" });
  expect(all.sheets.Expenses).toHaveLength(131);
  expect(Object.keys(all.sheets)).toEqual(["Expenses", "Totals", "Payments"]);
}

/** A refusal is said beside the button, nothing is saved, and the next try works. */
export async function checkFailureStaysOnThePage(page: Page) {
  await page.goto(`/g/${HOME}/expenses?q=market`);
  const url = /\/api\/groups\/\d+\/expenses\/export\//;
  await page.route(url, (route) => route.fulfill({ status: 400, json: { code: "export_too_large", detail: "30000 expenses, at most 20000. Choose a shorter period." } }));
  const form = await openExport(page);
  let saved = 0;
  page.on("download", () => (saved += 1));
  await form.getByRole("button", { name: "Export", exact: true }).click();
  await expect(form).toContainText("Choose a shorter period.");
  expect(saved).toBe(0);
  await page.unroute(url);
  const waiting = page.waitForEvent("download");
  await form.getByRole("button", { name: "Export", exact: true }).click();
  expect((await waiting).suggestedFilename()).toMatch(/^sharelo-home-\d{4}-\d\d-\d\d\.xlsx$/);
}

/** Compare people: the amounts on the cards and bars are the ones in the file. */
export async function checkCompare(page: Page) {
  await page.goto(`/g/${HOME}/insights?view=month&period=2026-04&scope=home&tab=compare`);
  const cards = page.getByTestId("person-card");
  await expect(cards).toHaveCount(2);
  const { name, sheets } = await exportFile(page, { file: "Excel" }, "Export table");
  expect(name).toMatch(/^sharelo-home-compare-/);
  const people = asRows(sheets.People);
  expect(people.map((p) => p.Person)).toEqual(["Alice", "Bea"]);
  for (const [i, person] of people.entries()) {
    const card = (await cards.nth(i).innerText()).replace(/,/g, "");
    for (const column of ["Spent (EUR)", "Shared (EUR)", "Personal (EUR)", "Paid (EUR)"]) expect(card, column).toContain(person[column]);
  }
  const categories = asRows(sheets.Categories);
  const bars = page.getByTestId("people-category");
  await expect(bars).toHaveCount(categories.length);
  for (const [i, category] of categories.entries()) {
    const text = (await bars.nth(i).innerText()).replace(/,/g, "");
    for (const part of [category.Category, category["Alice (EUR)"], category["Bea (EUR)"], category["Total (EUR)"]]) expect(text).toContain(part);
  }
  const marks = await page.getByTestId("people-mark").evaluateAll((all) => new Set(all.map((m) => m.getAttribute("data-key"))).size);
  expect(asRows(sheets["Over time"])).toHaveLength(marks);
}

/** Year in review: the headline's total, the months and the biggest expenses. */
export async function checkYear(page: Page) {
  await page.goto(`/g/${HOME}/insights/year?scope=home&year=2025`);
  const headline = page.getByTestId("review-headline");
  await expect(headline).toBeVisible();
  const { name, sheets } = await exportFile(page, { file: "Excel" }, "Export table");
  expect(name).toMatch(/^sharelo-home-year-2025-/);
  const [year] = asRows(sheets.Year);
  expect((await headline.innerText()).replace(/,/g, "")).toContain(`${year["Total (EUR)"]} EUR in 2025`);
  expect(sum(asRows(sheets.Months), "Amount (EUR)")).toBe(cents(year["Total (EUR)"]));
  const text = (await page.locator("body").innerText()).replace(/,/g, "");
  for (const row of asRows(sheets["Biggest expenses"])) expect(text).toContain(row["Amount (EUR)"]);
  for (const row of asRows(sheets.Trips)) expect(text).toContain(row["Amount (EUR)"]);
}
