// Tickets 029 and 071: budget rows as text, and which rows a page shows. The phone and the desktop
// both read this file, so they cannot disagree. Every money figure is an API field (spent,
// available, carried, over_by, ahead, projected); the only arithmetic here is a display ratio.
import type { Schemas } from "../api";
import { categoryListLink } from "./expenseFilters";
import { monthKeyName } from "./insights";
import { formatMoney, parseAmountForSubmit } from "./money";
import { lensListLink, type Lens, type Person } from "./people";

export type BudgetStatusRow = Schemas["BudgetStatusRow"];
export type BudgetState = BudgetStatusRow["state"];

export type BudgetSuggestion = Schemas["BudgetSuggestion"];
export type Period = "monthly" | "yearly";

export type BudgetLine = {
  spentText: string;
  percentText: string;
  stateWords: string | null;
  projectedText: string | null;
  /** The limit and what was carried, on a line of their own: never added up in words. */
  carriedText: string | null;
  paceText: string | null;
  barWidth: number;
  ariaLabel: string;
};

const isYearly = (row: { period?: string }) => row.period === "yearly";

/** 782 → "78.2%", 800 → "80%": tenths of a percent from the API, floored there. */
export function percentText(tenths: number | null): string {
  if (tenths === null) return "nothing left";
  const whole = Math.floor(tenths / 10);
  const rest = tenths % 10;
  return rest === 0 ? `${whole}%` : `${whole}.${rest}%`;
}

export function stateWords(row: Pick<BudgetStatusRow, "state" | "over_by_cents"> & { percent_tenths?: number | null }): string | null {
  if (row.state === "over") return `over by ${formatMoney(row.over_by_cents)}`;
  // With nothing available "nothing left" already says it.
  if (row.state === "warning" && row.percent_tenths !== null) return "almost used";
  return null;
}

/** "Limit 400.00 · −62.35 carried from November"; null when nothing came along. */
export function carriedText(row: Pick<BudgetStatusRow, "limit_cents" | "carried_cents" | "period_from">): string | null {
  if (!row.carried_cents) return null;
  const [year, month] = row.period_from.split("-").map(Number);
  const before = monthKeyName(month === 1 ? `${year - 1}-12` : `${year}-${String(month - 1).padStart(2, "0")}`).split(" ")[0];
  const carried = row.carried_cents > 0 ? `+${formatMoney(row.carried_cents)}` : formatMoney(row.carried_cents);
  return `Limit ${formatMoney(row.limit_cents)} · ${carried} carried from ${before}`;
}

/** "50% of the year has passed · 170.00 ahead": ahead always means more was spent. */
export function paceText(row: Pick<BudgetStatusRow, "year_passed_tenths" | "ahead_cents">): string | null {
  if (row.year_passed_tenths == null || row.ahead_cents == null) return null;
  const ahead = row.ahead_cents;
  const words = ahead === 0 ? "on pace" : ahead > 0 ? `${formatMoney(ahead)} ahead` : `${formatMoney(-ahead)} behind`;
  return `${Math.floor(row.year_passed_tenths / 10)}% of the year has passed · ${words}`;
}

export function budgetLine(row: BudgetStatusRow): BudgetLine {
  const available = formatMoney(row.available_cents ?? row.limit_cents);
  const pct = percentText(row.percent_tenths);
  const words = stateWords(row);
  const projectedText = row.projected_over && row.projected_cents != null ? `${row.projected_estimated ? "expected" : "at least"} ${formatMoney(row.projected_cents)}` : null;
  const carried = carriedText(row);
  const pace = paceText(row);
  const parts = [`${row.category_label}: ${formatMoney(row.spent_cents)} of ${available}`, pct, words, projectedText, carried, pace].filter(Boolean);
  return {
    spentText: `${formatMoney(row.spent_cents)} / ${available}`,
    percentText: pct,
    stateWords: words,
    projectedText,
    carriedText: carried,
    paceText: pace,
    barWidth: row.percent_tenths === null ? 100 : Math.min(100, row.percent_tenths / 10),
    ariaLabel: parts.join(", "),
  };
}

// ---- which budgets a page shows ---------------------------------------------------------------

export type BudgetView =
  | { kind: "rows"; title: string; rows: BudgetStatusRow[]; own: OwnBudgets | null }
  /** Paid is on: budgets count Spent. */
  | { kind: "paid" }
  /** One person, and nothing to show for them. */
  | { kind: "none"; text: string; mine: boolean }
  | { kind: "nothing" };

export type OwnBudgets = { id: number; text: string };

/** "2, 1 over, 1 almost used". */
function ownText(rows: BudgetStatusRow[]): string {
  const over = rows.filter((r) => r.state === "over").length;
  const warning = rows.filter((r) => r.state === "warning").length;
  return [String(rows.length), over ? `${over} over` : "", warning ? `${warning} almost used` : ""].filter(Boolean).join(", ");
}

export function budgetView(rows: BudgetStatusRow[], who: { lens: Lens; me: number | null; solo: boolean }): BudgetView {
  if (who.lens.measure === "paid") return rows.length > 0 ? { kind: "paid" } : { kind: "nothing" };
  const person: Person | null = who.lens.person;
  if (person) {
    const theirs = rows.filter((r) => r.person_id === person.id);
    if (theirs.length > 0) return { kind: "rows", title: `${person.label}’s budgets`, rows: theirs, own: null };
    const mine = person.id === who.me;
    // The same words whether they have none or keep them private: anything else would tell.
    return { kind: "none", mine, text: mine ? "You have no budgets of your own." : `No budgets to show for ${person.label}.` };
  }
  // A Home with one person has no person filter: everything is theirs.
  const shown = who.solo ? rows : rows.filter((r) => r.person_id == null);
  const own = who.solo || who.me === null ? [] : rows.filter((r) => r.person_id === who.me);
  if (shown.length === 0 && own.length === 0) return { kind: "nothing" };
  return { kind: "rows", title: "Budgets", rows: shown, own: own.length > 0 ? { id: who.me as number, text: `Your own budgets: ${ownText(own)}` } : null };
}

/** Monthly rows first, then the yearly ones under "This year" or "2025". */
export function byPeriod(rows: BudgetStatusRow[], today: string): { monthly: BudgetStatusRow[]; yearly: BudgetStatusRow[]; yearTitle: string } {
  const yearly = rows.filter(isYearly);
  const year = yearly[0]?.period_from.slice(0, 4) ?? "";
  return { monthly: rows.filter((r) => !isYearly(r)), yearly, yearTitle: year === today.slice(0, 4) ? "This year" : year };
}

/** The expenses behind a row: its own period and person, linked trips included, as it counts. */
export function budgetListLink(row: BudgetStatusRow, mainGroupId: number): string {
  const range = { from: row.period_from, to: row.period_to };
  if (row.person_id == null) return categoryListLink(mainGroupId, row.category_id, range, "spread");
  const lens: Lens = { person: { id: row.person_id, label: row.person_name ?? "", slot: 1 }, measure: "spent" };
  return lensListLink(lens, { scope: "home", groupId: mainGroupId, mainGroupId, range, category: row.category_id });
}

// ---- the form ---------------------------------------------------------------------------------

export type BudgetDraft = { category: string; who: "group" | "me"; period: Period; amount: string; carryOver: boolean; visible: boolean };
export const EMPTY_DRAFT: BudgetDraft = { category: "", who: "group", period: "monthly", amount: "", carryOver: false, visible: false };

export const limitLabel = (period: string | undefined) => (period === "yearly" ? "Yearly limit" : "Monthly limit");
export const perPeriod = (period: string | undefined) => (period === "yearly" ? "a year" : "a month");

export type BudgetBody = { category: number; amount_cents: number; period?: Period; person?: "me"; carry_over?: true; visible_to_others?: true };

/** What the form sends: only what differs from a monthly budget of the whole group, and never a
 *  choice whose control is not on screen. Null when the amount cannot be read. */
export function budgetBody(d: BudgetDraft): BudgetBody | null {
  const cents = parseAmountForSubmit(d.amount);
  if (cents === null) return null;
  return {
    category: Number(d.category) || 0,
    amount_cents: cents,
    ...(d.period === "yearly" ? { period: "yearly" as const } : {}),
    ...(d.who === "me" ? { person: "me" as const } : {}),
    ...(d.carryOver && d.period === "monthly" ? { carry_over: true as const } : {}),
    ...(d.visible && d.who === "me" ? { visible_to_others: true as const } : {}),
  };
}

export const AMOUNT_HINT = "Enter an amount like 400 or 400.00.";
export const BUDGETS_INTRO = "A limit per category, counting Home and linked trips. A change applies from this month on, for a yearly budget to the whole year.";

type BudgetRow = Schemas["BudgetOut"];
export type BudgetSection = { key: "group" | "mine" | "shared"; title: string | null; rows: BudgetRow[] };

/** Settings: the whole group's, mine, and those others let me see. One list alone needs no title. */
export function budgetSections(rows: BudgetRow[]): BudgetSection[] {
  const parts: BudgetSection[] = [
    { key: "group", title: "Whole group", rows: rows.filter((r) => r.person_id == null) },
    { key: "mine", title: "Yours", rows: rows.filter((r) => r.mine) },
    { key: "shared", title: "Shared with you", rows: rows.filter((r) => r.person_id != null && !r.mine) },
  ];
  const filled = parts.filter((p) => p.rows.length > 0);
  return filled.length === 1 && filled[0].key === "group" ? [{ ...filled[0], title: null }] : filled;
}

/** "Bea · carries over": what the limit alone does not say. */
export function budgetNotes(b: BudgetRow): string {
  const who = b.person_id != null && !b.mine ? (b.person_name ?? "") : "";
  return [who, b.carry_over ? "carries over" : "", b.mine && b.visible_to_others ? "others can see it" : ""].filter(Boolean).join(" · ");
}

export type SuggestionText = { headline: string; months: string | null; note: string | null; cents: number | null };

/** The suggested limit in words, with the months it is based on. */
export function suggestionText(s: BudgetSuggestion, period: Period): SuggestionText {
  if (s.months.length === 0) return { headline: "Not enough full months yet.", months: null, note: null, cents: null };
  const short = (key: string) => monthKeyName(key).slice(0, 3);
  const [first, last] = [s.months[0].month, s.months[s.months.length - 1].month];
  const [year, lastYear] = [first.slice(0, 4), last.slice(0, 4)];
  const span = first === last ? `${short(first)} ${year}` : `${short(first)}${year === lastYear ? "" : ` ${year}`}–${short(last)} ${lastYear}`;
  if (s.suggested_cents == null || s.average_cents == null) return { headline: `Nothing spent here in ${span}.`, months: null, note: null, cents: null };
  const average = `${formatMoney(s.average_cents)} a month`;
  return {
    headline: `Average of ${span}: ${average}${period === "yearly" ? " × 12 months" : ""}`,
    months: s.months.map((m) => `${short(m.month)} ${formatMoney(m.cents)}`).join(" · "),
    note: period === "yearly" ? "Trips and yearly bills can make this too high or too low." : null,
    cents: s.suggested_cents,
  };
}

/** "2026-11-01" → "2026-11", the status endpoint's month. */
export const monthParam = (from: string) => from.slice(0, 7);
