// Insights display helpers. Every money figure comes from the API in cents; this file only
// formats them, builds date ranges, and computes display ratios (bar lengths, percentages).
import { formatCents } from "./money";

export type PeriodKind = "month" | "year";
export type Period = { kind: PeriodKind; year: number; month: number }; // month 1–12; ignored for a year
export type Compare = "prev" | "last_year";
export type TripsMode = "lines" | "spread";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const pad = (n: number) => String(n).padStart(2, "0");
const daysIn = (year: number, month: number) => new Date(year, month, 0).getDate();
const iso = (year: number, month: number, day: number) => `${year}-${pad(month)}-${pad(day)}`;

export function currentPeriod(kind: PeriodKind, today: string): Period {
  return { kind, year: Number(today.slice(0, 4)), month: Number(today.slice(5, 7)) };
}

export function periodRange(p: Period): { from: string; to: string } {
  if (p.kind === "year") return { from: iso(p.year, 1, 1), to: iso(p.year, 12, 31) };
  return { from: iso(p.year, p.month, 1), to: iso(p.year, p.month, daysIn(p.year, p.month)) };
}

export function shiftPeriod(p: Period, step: number): Period {
  if (p.kind === "year") return { ...p, year: p.year + step };
  const index = p.year * 12 + (p.month - 1) + step;
  return { ...p, year: Math.floor(index / 12), month: (index % 12) + 1 };
}

/** The period holding `today` or a later one: "next" stops there. */
export function isCurrentOrLater(p: Period, today: string): boolean {
  const now = currentPeriod(p.kind, today);
  if (p.kind === "year") return p.year >= now.year;
  return p.year * 12 + p.month >= now.year * 12 + now.month;
}

export function isCurrent(p: Period, today: string): boolean {
  const now = currentPeriod(p.kind, today);
  return p.year === now.year && (p.kind === "year" || p.month === now.month);
}

export const periodLabel = (p: Period) => (p.kind === "year" ? String(p.year) : `${MONTHS[p.month - 1]} ${p.year}`);
const monthName = (month: number) => MONTHS[month - 1];
const shortMonth = (month: number) => MONTHS[month - 1].slice(0, 3);

/** Chips under the hero. A year has one comparison: the previous year is also "last year". */
export function compareOptions(p: Period): { value: Compare; label: string }[] {
  if (p.kind === "year") return [{ value: "prev", label: "vs last year" }];
  return [
    { value: "prev", label: "vs last month" },
    { value: "last_year", label: `vs ${shortMonth(p.month)} ${p.year - 1}` },
  ];
}

/** What the comparison period is called in sentences: "October", "November 2025", "2025". */
export function compareName(p: Period, mode: Compare): string {
  if (p.kind === "year") return String(p.year - 1);
  if (mode === "last_year") return `${monthName(p.month)} ${p.year - 1}`;
  const prev = shiftPeriod(p, -1);
  return prev.year === p.year ? monthName(prev.month) : `${monthName(prev.month)} ${prev.year}`;
}

/** "1842.30" → "1,842.30"; negatives with a minus sign. */
export function formatMoney(cents: number): string {
  const [whole, frac] = formatCents(Math.abs(cents)).split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${cents < 0 ? "−" : ""}${grouped}.${frac}`;
}

export const signedMoney = (cents: number) => (cents > 0 ? `+${formatMoney(cents)}` : formatMoney(cents));

/** Column labels: "18.9k" (thousands, truncated to one decimal, never rounded up), else whole units. */
export function compactMoney(cents: number): string {
  const units = Math.trunc(cents / 100);
  if (Math.abs(units) < 1000) return String(units);
  return `${Math.trunc(units / 100) / 10}k`;
}

/** Display ratio, not money: share of the total as a whole percent. */
export function percentOf(part: number, total: number): string {
  if (total <= 0) return "";
  return `${Math.round((part * 100) / total)}%`;
}

export function changePercent(diff: number, compare: number): string {
  if (compare === 0) return diff > 0 ? "new" : "";
  const value = Math.round((diff * 100) / compare);
  return value > 0 ? `+${value}%` : value < 0 ? `−${Math.abs(value)}%` : "0%";
}

/** Bar length as a CSS percentage of the largest value (display ratio). */
export function barWidth(value: number, max: number): string {
  if (max <= 0 || value <= 0) return "0%";
  return `${Math.max(1, Math.round((value * 1000) / max) / 10)}%`;
}

export function heroSubtitle(p: Period, today: string, compare: { name: string; diff: number } | null, perMonth: number | null | undefined): string {
  const current = isCurrent(p, today);
  if (p.kind === "year") {
    const head = current ? `spent so far in ${p.year}` : `spent in ${p.year}`;
    return perMonth != null ? `${head} · about ${formatMoney(perMonth)} a month` : head;
  }
  const head = `spent in ${monthName(p.month)}`;
  if (!compare) return head;
  if (compare.diff === 0) return `${head} · same as ${compare.name}`;
  const word = compare.diff > 0 ? "more" : "less";
  return `${head} · ${formatMoney(Math.abs(compare.diff))} ${word} than ${compare.name}`;
}

/** "Day 28 of 30 at this month's pace" for the current period. */
export function paceText(p: Period, today: string): string {
  const { from, to } = periodRange(p);
  const day = (a: string, b: string) => Math.round((Date.parse(b) - Date.parse(a)) / 86_400_000) + 1;
  return `Day ${day(from, today)} of ${day(from, to)} at this ${p.kind === "year" ? "year" : "month"}'s pace`;
}

export function periodEndText(p: Period): string {
  return p.kind === "year" ? `by 31 December` : `by ${daysIn(p.year, p.month)} ${monthName(p.month)}`;
}

/** Last `n` months ending at the period's month (a year: its 12 months). Keys are YYYY-MM. */
export function monthColumns(p: Period, n = 6): { key: string; label: string }[] {
  if (p.kind === "year") return MONTHS.map((name, i) => ({ key: `${p.year}-${pad(i + 1)}`, label: name[0] }));
  const out = [];
  for (let step = n - 1; step >= 0; step -= 1) {
    const m = shiftPeriod(p, -step);
    out.push({ key: `${m.year}-${pad(m.month)}`, label: shortMonth(m.month) });
  }
  return out;
}

export function monthSpan(p: Period, n = 6): { from: string; to: string } {
  if (p.kind === "year") return periodRange(p);
  return { from: periodRange(shiftPeriod(p, -(n - 1))).from, to: periodRange(p).to };
}

/** "July · 5 days"; a trip over two months "Jun–Jul · 9 days". */
export function tripMeta(first: string, last: string, days: number): string {
  const a = Number(first.slice(5, 7));
  const b = Number(last.slice(5, 7));
  const when = a === b ? monthName(a) : `${shortMonth(a)}–${shortMonth(b)}`;
  return `${when} · ${days} ${days === 1 ? "day" : "days"}`;
}

export function shortDate(date: string): string {
  return `${Number(date.slice(8, 10))} ${shortMonth(Number(date.slice(5, 7)))}`;
}

// Per-device preferences (ticket: remembered per device). Storage can throw (private mode).
export function readPref<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  try {
    const value = window.localStorage.getItem(key);
    return allowed.includes(value as T) ? (value as T) : fallback;
  } catch {
    return fallback;
  }
}

export function writePref(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // not remembered on this device; the page works the same
  }
}

export const PREF_COMPARE = "sharelo.insights.compare";
export const PREF_TRIPS = "sharelo.insights.trips";

/** Subscriptions card (031): "monthly" / "yearly" as the rule's frequency. */
export const frequencyText = (frequency: string | undefined) => (frequency === "yearly" ? "yearly" : "monthly");

/** The rule on its group's Recurring page (Recurring scrolls to `#rule-<id>`). */
export const subscriptionLink = (row: { group_id?: number; rule_id?: number }) => `/g/${row.group_id}/recurring#rule-${row.rule_id}`;

/** Top shops (031): the MAIN group's expense list filtered to the shop over the card's period. */
export function shopLink(mainGroupId: number, row: { merchant?: string; label: string }, range: { from: string; to: string }): string {
  const query = new URLSearchParams({ merchant: row.merchant ?? "", shop: row.label, from: range.from, to: range.to });
  return `/g/${mainGroupId}/expenses?${query.toString()}`;
}

export const visitsText = (count: number | undefined) => (count === 1 ? "1 visit" : `${count ?? 0} visits`);

/** The Insights subtitle word: a solo Home (036) is one person's spending. */
export const sharesWord = (homeIsSolo: boolean) => (homeIsSolo ? "my spending" : "our shares");
