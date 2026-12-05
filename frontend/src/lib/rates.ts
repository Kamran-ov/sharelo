// Typed exchange rates for an import (049). The server asks with `rates_missing`; the person types
// "1 EUR = x <currency>" (the stored direction). Rates stay decimal STRINGS end to end: no float
// ever touches them, so what is typed is what the server stores.
import type { Schemas } from "../api";

export type MissingRates = Schemas["MissingRates"];
export type ManualRate = Schemas["ManualRate"];

const RATE = /^(\d{1,10})(?:[.,](\d{1,8}))?$/;

/** "30788,57" → "30788.57"; null for anything the server would refuse (0, signs, 9 decimals). */
export function parseRateInput(text: string): string | null {
  const m = RATE.exec(text.trim());
  if (!m) return null;
  const value = m[2] === undefined ? m[1] : `${m[1]}.${m[2]}`;
  if (/^[0.]+$/.test(value)) return null;
  return value;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function day(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return `${d} ${MONTHS[m - 1]} ${y}`;
}

/** "VND · 2 days, 10 Apr 2026 – 12 Apr 2026" */
export function missingLabel(m: MissingRates): string {
  const span = m.from === m.to ? day(m.from) : `${day(m.from)} – ${day(m.to)}`;
  return `${m.currency} · ${m.days} day${m.days === 1 ? "" : "s"}, ${span}`;
}

/**
 * The `manual_rates` to send: earlier entries kept, and one entry per missing currency whose typed
 * text parses (replacing an earlier entry for that currency). Null when a missing currency has no
 * usable rate yet.
 */
export function manualRatesFor(missing: MissingRates[], typed: Record<string, string>, earlier: ManualRate[]): ManualRate[] | null {
  const out = new Map(earlier.map((e) => [e.currency, e]));
  for (const m of missing) {
    const rate = parseRateInput(typed[m.currency] ?? "");
    if (rate === null) return null;
    out.set(m.currency, { currency: m.currency, from: m.from, to: m.to, rate });
  }
  return [...out.values()];
}
