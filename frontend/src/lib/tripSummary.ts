// Ticket 082: a finished trip as words and rows, and the table of trips. `summaryModel` is the ONE
// source of the page, the image and the print view (as 065's `reviewModel`). What is hidden is never
// written here, so there is nothing to leak into a label, a file name or a tooltip. Every figure
// comes from the API in cents.
import type { GroupDetail, Schemas } from "../api";
import { shortDay } from "./dates";
import { foldText } from "./highlight";
import { periodSearch } from "./insights";
import { formatMoney } from "./money";
import { maskAmounts, share, type ReviewModel, type ReviewRow, type ReviewSection } from "./yearReview";

export type TripSummary = Schemas["TripSummary"];
export type TripCompare = Schemas["TripCompare"];
export type CompareRow = TripCompare["trips"][number];

export const summaryPath = (groupId: number) => `/groups/${groupId}/trip/summary/`;
export const COMPARE_PATH = "/trips/compare/";

export interface SummaryContext {
  name: string;
  /** My own member id: my name is never hidden. */
  me: number | null;
  solo: boolean;
}
export interface Shown {
  amounts: boolean;
  names: boolean;
}

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
export const fullDay = (d: string) => `${shortDay(d)} ${d.slice(0, 4)}`;

/** "10 – 19 Dec 2026" with as few repeated words as the dates allow. */
export function rangeText(first: string, last: string): string {
  if (first === last) return fullDay(first);
  if (first.slice(0, 7) === last.slice(0, 7)) return `${Number(first.slice(8))} – ${fullDay(last)}`;
  return `${first.slice(0, 4) === last.slice(0, 4) ? shortDay(first) : fullDay(first)} – ${fullDay(last)}`;
}

// ---- hidden names ----

const WORD = /[\p{L}\p{M}\p{N}]+/gu;

/** Every word of these names becomes "…", whatever its case or accents. A single letter counts only
 *  when it is the whole name: "Ann B" must not empty every "b" out of a text. */
export function maskNames(text: string, names: string[]): string {
  const hidden = new Set(names.flatMap((name) => (name.match(WORD) ?? []).filter((w, _, all) => w.length > 1 || all.length === 1)).map(foldText));
  return text.replace(WORD, (word) => (hidden.has(foldText(word)) ? "…" : word));
}

// ---- the model ----

/** Who is counted for "per person per day", in words. */
function countedText(r: TripSummary, nameOf: (id: number) => string, names: boolean): string {
  const days = r.days ?? 0;
  const counted = `${plural(r.people_count, "person", "people")}, each counted for ${days === 1 ? "the one day" : `all ${days} days`}.`;
  const out = r.people.filter((p) => p.expense_count === 0);
  if (out.length === 0) return counted;
  const who = names ? out.map((p) => nameOf(p.person)).join(", ") : plural(out.length, "person", "people");
  return `${counted} ${who} ${out.length === 1 ? "has no share in any expense and is" : "have no share in any expense and are"} not counted.`;
}

/** Against the whole group's budget. Personal budgets are not in the model, so never in a file. */
function budgetText(r: TripSummary, amounts: boolean): string {
  const budget = r.budgets.find((b) => b.person_id === null);
  if (!budget) return "";
  const left = budget.left_cents;
  if (left === 0) return "Exactly the budget.";
  const by = share(Math.abs(left), budget.amount_cents);
  const side = left < 0 ? "over" : "under";
  return amounts ? `${formatMoney(Math.abs(left))} (${by}) ${side} the budget of ${formatMoney(budget.amount_cents)}.` : `${by} ${side} the budget.`;
}

export function summaryModel(r: TripSummary, ctx: SummaryContext, { amounts, names }: Shown): ReviewModel {
  const total = r.total_cents;
  const others = r.people.filter((p) => p.person !== ctx.me);
  const otherNames = others.map((p) => p.label);
  const text = (s: string) => {
    const kept = names ? s : maskNames(s, otherNames);
    return amounts ? kept : maskAmounts(kept, r.currency);
  };
  const nameOf = (id: number) => {
    const at = others.findIndex((p) => p.person === id);
    if (!names && at >= 0) return `Person ${at + 1}`;
    const label = r.people.find((p) => p.person === id)?.label ?? "?";
    return amounts ? label : maskAmounts(label, r.currency);
  };
  const figure = (cents: number) => (amounts ? formatMoney(cents) : share(cents, total));
  const part = (cents: number) => (amounts ? share(cents, total) : undefined);
  const notes = (...parts: (string | false | undefined)[]) => parts.filter(Boolean).join(" · ") || undefined;
  const sections: ReviewSection[] = [];
  const add = (key: string, title: string, sentence: string, rows: (Omit<ReviewRow, "ratio"> & { cents: number })[]) => {
    const max = Math.max(1, ...rows.map((x) => x.cents));
    if (rows.length > 0) sections.push({ key, title, sentence, kind: "bars", rows: rows.map(({ cents, ...x }) => ({ ...x, ratio: cents / max })) });
  };

  const dates = r.first && r.last && r.days ? `${rangeText(r.first, r.last)} · ${plural(r.days, "day")}` : null;
  const guessed = dates && (!r.start_date || !r.end_date) ? ". Counted from the first to the last daily expense." : "";
  const perDay = r.per_day_cents !== null && r.days !== 1 ? `, ${formatMoney(r.per_day_cents)} a day` : "";
  const perPerson = amounts && r.people_count > 1 && r.per_person_day_cents !== null ? `${formatMoney(r.per_person_day_cents)} per person per day.` : "";
  const model: ReviewModel = {
    title: `Trip summary – ${text(ctx.name)}`,
    until: dates && `${dates}${guessed}`,
    headline: amounts ? `The trip cost ${formatMoney(total)} ${r.currency}${perDay}.` : "Every figure is a share of what the trip cost.",
    compare: [perPerson, budgetText(r, amounts)].filter(Boolean).join(" "),
    sections,
  };
  if (total <= 0) return model;

  if (r.advance_cents > 0) {
    add("parts", "Before and during", `${share(r.advance_cents, total)} was paid in advance.`, [
      { key: "advance", label: "Paid in advance", value: figure(r.advance_cents), note: part(r.advance_cents), cents: r.advance_cents },
      {
        key: "spot",
        label: "On the spot",
        value: figure(r.on_spot_cents),
        note: notes(part(r.on_spot_cents), amounts && r.on_spot_per_day_cents !== null && `${formatMoney(r.on_spot_per_day_cents)} a day`),
        cents: r.on_spot_cents,
      },
    ]);
  }

  const categories = r.categories.filter((c) => c.cents > 0);
  add(
    "categories",
    "Where it went",
    categories.length > 0 ? `Most went to ${text(categories[0].label)}: ${share(categories[0].cents, total)} of the trip.` : "", // load-state: a finished answer
    categories.map((c) => ({ key: c.key, label: text(c.label), value: figure(c.cents), note: part(c.cents), cents: c.cents })),
  );

  if (!ctx.solo && r.people.length > 1) {
    const counted = r.people.filter((p) => p.spent_cents > 0 || p.paid_cents > 0);
    add(
      "people",
      "Per person",
      countedText(r, nameOf, names),
      counted.map((p) => ({
        key: String(p.person),
        label: nameOf(p.person),
        value: figure(p.spent_cents),
        note: notes(
          amounts && p.per_day_cents !== null && `${formatMoney(p.per_day_cents)} a day`,
          `Paid ${figure(p.paid_cents)}`,
          `Share in ${p.expense_count} of ${plural(r.expense_count, "expense")}`,
        ),
        slot: p.color_slot,
        cents: p.spent_cents,
      })),
    );
  }

  if (r.top_day && r.days !== 1) {
    const { date, cents, advance_cents: before } = r.top_day;
    // "of it" is of this day, not of the trip as every other share.
    const ofIt = before > 0 ? `${amounts ? formatMoney(before) : share(before, cents)} of it was paid in advance.` : "";
    add("day", "Most expensive day", ofIt, [{ key: date, label: fullDay(date), value: figure(cents), note: part(cents), cents }]);
  }

  add(
    "expenses",
    "Biggest expenses",
    names ? "" : "Shown by category, because a description can hold a name.",
    r.top_expenses.map((e) => ({
      key: e.key,
      // With names hidden the description stays out: no list of names could catch "Dinner with Carla".
      label: text((names && e.label) || e.category || "Expense"),
      value: figure(e.cents),
      note: notes(e.date && fullDay(e.date), names && e.label !== "" && text(e.category ?? "")),
      cents: e.cents,
    })),
  );
  return model;
}

/** Personal budgets I may see, for the page only. */
export function personalBudgets(r: TripSummary): { key: number; label: string; text: string }[] {
  return r.budgets
    .filter((b) => b.person_id !== null)
    .map((b) => {
      const left = b.left_cents;
      const result = left === 0 ? "exactly the budget" : `${formatMoney(Math.abs(left))} ${left < 0 ? "over" : "under"}`;
      return { key: b.person_id as number, label: b.mine ? "My budget" : `Budget of ${b.person_name}`, text: `${formatMoney(b.amount_cents)} planned, ${formatMoney(b.spent_cents)} spent: ${result}` };
    });
}

/** Insights of this group over what is counted here. The phone has no free range (054): there the year, when that holds all. */
export function insightsLink(groupId: number, r: TripSummary, desktop: boolean): string {
  if (!r.from || !r.to) return `/g/${groupId}/insights?scope=group`;
  const year = r.from.slice(0, 4);
  const period = periodSearch(!desktop && year === r.to.slice(0, 4) ? { kind: "year", year: Number(year), month: 1 } : { kind: "range", from: r.from, to: r.to });
  return `/g/${groupId}/insights?${new URLSearchParams({ scope: "group", ...period }).toString()}`;
}

// ---- compare ----

export const SORTS = ["trip", "dates", "days", "people", "total", "perDay"] as const;
export type SortId = (typeof SORTS)[number];
export interface TripSort {
  id: SortId;
  dir: "asc" | "desc";
}
export const SORT_LABEL: Record<SortId, string> = { trip: "Trip", dates: "Dates", days: "Days", people: "People", total: "Total", perDay: "Per person per day" };
export const NEWEST: TripSort = { id: "dates", dir: "desc" };

/** `?sort=-total`; anything else is the newest first. */
export function readTripSort(params: URLSearchParams): TripSort {
  const raw = params.get("sort") ?? "";
  const id = raw.replace(/^-/, "") as SortId;
  return SORTS.includes(id) ? { id, dir: raw.startsWith("-") ? "desc" : "asc" } : NEWEST;
}
export const tripSortParam = (s: TripSort) => `${s.dir === "desc" ? "-" : ""}${s.id}`;

const VALUE: Record<SortId, (t: CompareRow) => string | number | null> = {
  trip: (t) => foldText(t.name),
  dates: (t) => t.last,
  days: (t) => t.days,
  people: (t) => t.people_count,
  // In one currency, or 1,000 yen would be more than 900 euros.
  total: (t) => t.converted?.total_cents ?? null,
  perDay: (t) => t.converted?.per_person_day_cents ?? null,
};

/** A trip without a value goes last in both directions. */
export function sortTrips(rows: CompareRow[], sort: TripSort): CompareRow[] {
  const value = VALUE[sort.id];
  const sign = sort.dir === "asc" ? 1 : -1;
  return [...rows].sort((x, y) => {
    const [a, b] = [value(x), value(y)];
    if (a === null || b === null) return a === b ? y.group_id - x.group_id : a === null ? 1 : -1;
    const order = typeof a === "number" && typeof b === "number" ? a - b : String(a).localeCompare(String(b));
    return sign * order || y.group_id - x.group_id;
  });
}

/** An amount of a trip, and beside it the amount in the table's currency when that is another one. */
export function comparedMoney(t: CompareRow, key: "total_cents" | "per_person_day_cents", currency: string): { own: string; same: string | null } {
  const own = t[key];
  if (own === null) return { own: "–", same: null };
  const converted = t.converted?.[key] ?? null;
  const same = t.currency === currency ? null : converted === null ? `no rate to ${currency}` : `≈ ${formatMoney(converted)} ${currency}`;
  return { own: `${formatMoney(own)} ${t.currency}`, same };
}

export const summaryContext = (group: Pick<GroupDetail, "name" | "my_member_id" | "is_solo">): SummaryContext => ({ name: group.name, me: group.my_member_id, solo: group.is_solo });
