// Ticket 064: files and shots shared by the bank review and format specs (phone and desktop).
import path from "node:path";

import type { Page } from "@playwright/test";

const SHOTS = path.resolve(process.cwd(), "../docs/screenshots/064");

/** One screen in light and dark: `docs/screenshots/064/<name>-<layout>-<mode>.png`. */
export async function shootBoth(page: Page, name: string, layout: "phone" | "desktop") {
  for (const mode of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: mode });
    await page.screenshot({ path: path.join(SHOTS, `${name}-${layout}-${mode}.png`) });
  }
  await page.emulateMedia({ colorScheme: "light" });
}

const file = (name: string, lines: string[]) => ({ name, mimeType: "text/csv", buffer: Buffer.from(lines.join("\n") + "\n") });

/** Card payments for the seeded Revolut format: one per shop, distinct amounts, so nothing is flagged. */
export function revolut(name: string, shops: string[], firstDay = 2) {
  const lines = ["Type,Product,Started Date,Completed Date,Description,Amount,Fee,Currency,State,Balance"];
  shops.forEach((shop, i) => {
    const day = `2026-11-${String(firstDay + i).padStart(2, "0")}`;
    lines.push(`CARD_PAYMENT,Current,${day} 10:00:00,${day} 10:00:30,${shop},-${firstDay}${i}.50,0.00,EUR,COMPLETED,1000.00`);
  });
  return file(name, lines);
}

/** An Italian export with a `Tipo` column: [Tipo, text, amount] per line. */
export function tipo(name: string, rows: [string, string, string][]) {
  return file(name, ["Data,Tipo,Descrizione,Importo,Valuta", ...rows.map(([kind, text, amount], i) => `${String(i + 1).padStart(2, "0")}/11/2026,${kind},${text},${amount},EUR`)]);
}

export const TIPO_SAMPLE = tipo("sample.csv", [
  ["Pagamento", "Bar Roma", "-3.50"],
  ["Cambio valuta", "EUR USD", "-50.00"],
  ["Pagamento", "Farmacia", "-12.00"],
]);
