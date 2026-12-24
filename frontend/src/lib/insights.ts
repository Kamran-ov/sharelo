// Insights display helpers. Every money figure comes from the API in cents; this file only
// formats them, builds date ranges, and computes display ratios (bar lengths, percentages).
import { formatMoney } from "./money";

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

export function heroSubtitle(p: Period, today: string, compare: { name: string; diff: number } | null, perMonth: number | null | undefined, verb = "spent"): string {
  const current = isCurrent(p, today);
  if (p.kind === "year") {
    const head = current ? `${verb} so far in ${p.year}` : `${verb} in ${p.year}`;
    return perMonth != null ? `${head} · about ${formatMoney(perMonth)} a month` : head;
  }
  const head = `${verb} in ${monthName(p.month)}`;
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

/** Subscriptions card (031): "monthly" / "yearly" as the rule's frequency; a tracked payment may be weekly (066). */
export const frequencyText = (frequency: string | undefined) => (frequency === "yearly" || frequency === "weekly" ? frequency : "monthly");

/** The rule or tracked payment on its group's Recurring page, which scrolls to `#rule-<id>` / `#sub-<id>`. */
export const subscriptionLink = (row: { group_id?: number; rule_id?: number; tracked_id?: number }) =>
  `/g/${row.group_id}/recurring#${row.rule_id === undefined ? `sub-${row.tracked_id}` : `rule-${row.rule_id}`}`;

/** Top shops (031): the MAIN group's expense list filtered to the shop over the card's period. */
export function shopLink(mainGroupId: number, row: { merchant?: string; label: string }, range: { from: string; to: string }): string {
  const query = new URLSearchParams({ merchant: row.merchant ?? "", shop: row.label, from: range.from, to: range.to });
  return `/g/${mainGroupId}/expenses?${query.toString()}`;
}

export const visitsText = (count: number | undefined) => (count === 1 ? "1 visit" : `${count ?? 0} visits`);

/** The Insights subtitle word: a solo Home (036) is one person's spending. */
export const sharesWord = (homeIsSolo: boolean) => (homeIsSolo ? "my spending" : "our shares");

// ---- 051: Insights inside every group -------------------------------------------------------

export type InsightScope = "group" | "home";
export const PREF_SCOPE = "sharelo.insights.scope";

type ScopeViewer = { authenticated?: boolean; profile?: { main_group_id?: number | null } | null } | undefined;
type ScopeGroup = { is_main?: boolean; link_active?: boolean | null };

/** Which Insights scopes this viewer has in this group. Home only for a profile with a main group,
 *  inside that main group or a group actively linked to it; `needsMain` asks a profile without a
 *  main group to choose one (guests: neither). */
export function insightScopes(me: ScopeViewer, group: ScopeGroup): { options: InsightScope[]; needsMain: boolean } {
  const profile = me?.authenticated ? me.profile : null;
  if (!profile) return { options: ["group"], needsMain: false };
  if (profile.main_group_id == null) return { options: ["group"], needsMain: true };
  const home = group.is_main === true || group.link_active === true;
  return { options: home ? ["group", "home"] : ["group"], needsMain: false };
}

/** The remembered scope when it is offered here, else "group". */
export function chooseScope(saved: string | null, options: InsightScope[]): InsightScope {
  return saved === "home" && options.includes("home") ? "home" : "group";
}

/** Group scope with no period in the URL: a group whose last expense is before the current month
 *  opens on that month (a past trip opens on the trip, not on an empty month). */
export function defaultGroupPeriod(kind: PeriodKind, today: string, last: string | null | undefined): Period {
  const now = currentPeriod(kind, today);
  if (!last || last.slice(0, 7) >= today.slice(0, 7)) return now;
  return currentPeriod(kind, last);
}

/** Year over year needs at least 13 calendar months between the first and last expense. */
export function spansThirteenMonths(first: string | null | undefined, last: string | null | undefined): boolean {
  if (!first || !last) return false;
  const months = (Number(last.slice(0, 4)) - Number(first.slice(0, 4))) * 12 + (Number(last.slice(5, 7)) - Number(first.slice(5, 7))) + 1;
  return months >= 13;
}

/** 065: a year in review needs a span of more than 60 days, counted as `by=day` counts them
 *  (the server's `DAY_CARD_MAX_DAYS`; it refuses the others with `year_review_too_short`). */
export const reviewable = (days: number | null | undefined) => (days ?? 0) > 60;

/** "5 days · 3–7 Jul" for the By day card. */
export function daySpanText(first: string, last: string, days: number): string {
  const range = first === last ? shortDate(first) : `${shortDate(first)} – ${shortDate(last)}`;
  return `${days} ${days === 1 ? "day" : "days"} · ${range}`;
}

// ---- 054: a free date range (desktop) and the one reader of the period in the URL -----------

export type RangePeriod = { kind: "range"; from: string; to: string };
/** What the URL can name: a month, a year, or (desktop) a free range. */
export type AnyPeriod = Period | RangePeriod;

const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;

function validDay(s: string | null): s is string {
  if (!s || !ISO_DAY.test(s)) return false;
  const [y, m, d] = [Number(s.slice(0, 4)), Number(s.slice(5, 7)), Number(s.slice(8, 10))];
  return m >= 1 && m <= 12 && d >= 1 && d <= daysIn(y, m) && y >= 1900 && y <= 2999;
}

const monthOf = (day: string): Period => ({ kind: "month", year: Number(day.slice(0, 4)), month: Number(day.slice(5, 7)) });

/**
 * The period the URL names (`view=month|year&period=…`, or `view=range&from=…&to=…`). Without
 * one: the current month/year, or for a group view (`last` given) the month of its last expense
 * (051). An invalid range is never replaced silently: the answer carries `invalid` (the reason)
 * and the month of `from` (else the default), the same month the phone's range notice shows.
 */
export function readPeriod(params: URLSearchParams, today: string, last?: string | null): { period: AnyPeriod; invalid: string | null } {
  const view = params.get("view");
  const kind: PeriodKind = view === "year" ? "year" : "month";
  const fallback = last === undefined ? currentPeriod(kind, today) : defaultGroupPeriod(kind, today, last);
  if (view === "range") {
    const from = params.get("from");
    const to = params.get("to");
    const backup = validDay(from) ? monthOf(from) : currentPeriod("month", today);
    if (!validDay(from) || !validDay(to)) return { period: backup, invalid: "the dates are not valid" };
    if (from > to) return { period: backup, invalid: "From is after To" };
    // The API refuses `to` on or after `from` + 5 years (`range_too_long`).
    if (`${Number(from.slice(0, 4)) + 5}${from.slice(4)}` <= to) return { period: backup, invalid: "a range is at most 5 years" };
    return { period: { kind: "range", from, to }, invalid: null };
  }
  const raw = params.get("period") ?? "";
  const match = /^(\d{4})(?:-(\d{2}))?$/.exec(raw);
  const period: Period = match ? { kind, year: Number(match[1]), month: match[2] ? Number(match[2]) : fallback.month } : fallback;
  return { period, invalid: null };
}

/** The URL query of a period (the inverse of `readPeriod`). */
export function periodSearch(p: AnyPeriod): Record<string, string> {
  if (p.kind === "range") return { view: "range", from: p.from, to: p.to };
  return { view: p.kind, period: p.kind === "year" ? String(p.year) : `${p.year}-${pad(p.month)}` };
}

export function anyRange(p: AnyPeriod): { from: string; to: string } {
  return p.kind === "range" ? { from: p.from, to: p.to } : periodRange(p);
}

/** The phone has no range controls: a range URL shows the month of `from`, with a notice. */
export function phonePeriod(p: AnyPeriod, invalid: string | null): { period: Period; rangeNotice: boolean } {
  if (p.kind === "range") return { period: monthOf(p.from), rangeNotice: true };
  return { period: p, rangeNotice: invalid !== null };
}

export const rangeNoticeText = (p: Period) => `Date ranges are shown on a wide screen; showing ${periodLabel(p)}`;

export function anyLabel(p: AnyPeriod): string {
  if (p.kind !== "range") return periodLabel(p);
  return p.from === p.to ? shortDateYear(p.from) : `${shortDateYear(p.from)} – ${shortDateYear(p.to)}`;
}

export const shortDateYear = (date: string) => `${shortDate(date)} ${date.slice(0, 4)}`;

/** Month keys (YYYY-MM) from `from`'s month to `to`'s month, inclusive. */
export function rangeMonths(from: string, to: string): { key: string; label: string }[] {
  const out = [];
  let y = Number(from.slice(0, 4));
  let m = Number(from.slice(5, 7));
  const end = Number(to.slice(0, 4)) * 12 + Number(to.slice(5, 7));
  while (y * 12 + m <= end) {
    out.push({ key: `${y}-${pad(m)}`, label: `${shortMonth(m)}${m === 1 || out.length === 0 ? ` ${String(y).slice(2)}` : ""}` });
    m += 1;
    if (m > 12) [y, m] = [y + 1, 1];
  }
  return out;
}

export const monthKeyName = (key: string) => `${monthName(Number(key.slice(5, 7)))} ${key.slice(0, 4)}`;
