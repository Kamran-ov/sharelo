// Ticket 065: the year in review as words and rows. `reviewModel` is the ONE source of the page,
// the image and the print view. With `amounts: false` no amount is ever formatted here, so there
// is none to leak into a label, an aria-label or a tooltip. Every figure comes from the API in
// cents; this file only formats them and computes display ratios.
import type { Schemas } from "../api";
import { compactMoney, monthKeyName, shortDate } from "./insights";
import { formatMoney } from "./money";

export type YearReview = Schemas["YearReview"];
export type ReviewRow = {
  key: string;
  label: string;
  /** The figure as shown: an amount, or a share of the year when amounts are hidden. */
  value: string;
  note?: string;
  /** Bar length against the largest row, 0–1. */
  ratio: number;
  /** Columns only: the figure in a few characters, and whether the narrow chart prints it. */
  short?: string;
  mark?: boolean;
  slot?: number;
};
export type ReviewSection = { key: string; title: string; sentence: string; kind: "columns" | "bars"; rows: ReviewRow[] };
export type ReviewModel = { title: string; until: string | null; headline: string; compare: string; sections: ReviewSection[] };
export type ReviewContext = {
  /** The group, or "Home". */
  name: string;
  home: boolean;
  /** One person's review; null = everyone. */
  person: string | null;
  /** A personal tracker speaks of "You". */
  solo: boolean;
};

const TOP_CATEGORIES = 6;

/** Display ratio: part of the whole as a percent; a small part is "<1%", never "0%". */
export function share(part: number, whole: number): string {
  if (whole <= 0 || part <= 0) return "0%";
  const value = Math.round((part * 100) / whole);
  return value === 0 ? "<1%" : `${value}%`;
}

/** The parts of a shown share as percents that add up to it (largest remainder), so "50%" never
 *  reads "Shared 50% · Personal 1%". A part too small for a whole percent is "<1%". */
export function shareParts(parts: number[], whole: number): string[] {
  const sum = parts.reduce((a, b) => a + b, 0);
  if (whole <= 0 || sum <= 0) return parts.map(() => "0%");
  const exact = parts.map((p) => (p * 100) / whole);
  const out = exact.map(Math.floor);
  const left = Math.round((sum * 100) / whole) - out.reduce((a, b) => a + b, 0);
  const order = exact.map((e, i) => ({ i, rest: e - Math.floor(e) })).sort((a, b) => b.rest - a.rest || a.i - b.i);
  order.slice(0, Math.max(0, left)).forEach(({ i }) => (out[i] += 1));
  return out.map((v, i) => (v === 0 && parts[i] > 0 ? "<1%" : `${v}%`));
}

const CODES = "EUR|USD|GBP|CHF|JPY|CNY|INR|TRY|AZN|SEK|NOK|DKK|PLN|CZK|HUF|RON|CAD|AUD|euros?|dollars?";
const NUMBER = "\\d+(?:[.,'’\\u00a0\\u202f]\\d+)*";
const MONEY = [
  // next to a currency sign or code, on either side
  (codes: string) => new RegExp(`(?:[€$£¥₹₺₼]|\\b(?:${codes})\\b)\\s?${NUMBER}`, "gi"),
  (codes: string) => new RegExp(`${NUMBER}\\s?(?:[€$£¥₹₺₼]|(?:${codes})\\b)`, "gi"),
  // grouped thousands, or exactly two decimals
  () => /\d{1,3}(?:[.,'’\u00a0\u202f]\d{3})+(?:[.,]\d{1,2})?(?!\d)/g,
  () => /\d+[.,]\d{2}(?!\d)/g,
];

/** Amounts people typed into a name ("Gift 50.00", "€200 deposit") become "…". */
export function maskAmounts(text: string, currency = ""): string {
  const codes = /^[A-Z]{3}$/.test(currency) ? `${CODES}|${currency}` : CODES;
  return MONEY.reduce((out, rule) => out.replace(rule(codes), "…"), text);
}

const monthOf = (key: string) => monthKeyName(key).split(" ")[0];
const longDate = (iso: string) => `${Number(iso.slice(8, 10))} ${monthOf(iso.slice(0, 7))}`;
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** Every sentence about a missing comparison; never a percentage. */
export function noCompareText(r: YearReview): string {
  const why = r.no_compare;
  if (!why) return "";
  const before = r.year - 1;
  if (why.reason === "starts_later") return `${before} starts on ${longDate(why.first ?? `${before}-01-01`)}, so there is no comparison.`;
  if (why.reason === "empty") return `Nothing was spent in ${before}, so there is no comparison.`;
  return "There is no earlier year to compare with.";
}

export function reviewModel(r: YearReview, ctx: ReviewContext, { amounts }: { amounts: boolean }): ReviewModel {
  const total = r.total_cents;
  const text = (s: string) => (amounts ? s : maskAmounts(s, r.currency));
  /** The figure of a row: its amount, or its part of the year. */
  const figure = (cents: number) => (amounts ? formatMoney(cents) : share(cents, total));
  /** Beside an amount the part of the year; hidden amounts already show it. */
  const part = (cents: number) => (amounts ? share(cents, total) : undefined);
  const ratios = (values: number[]) => {
    const max = Math.max(0, ...values.map(Math.abs));
    return values.map((v) => (max > 0 ? Math.abs(v) / max : 0));
  };
  const name = text(ctx.name);
  const who = ctx.person ? `${text(ctx.person)} spent` : ctx.solo ? "You spent" : "Together you spent";
  const sections: ReviewSection[] = [];
  const add = (section: ReviewSection) => {
    if (section.rows.length > 0) sections.push(section);
  };

  // ---- the year in one sentence ----
  const lateStart = r.no_compare?.reason === "first_year" && r.no_compare.first && r.no_compare.first.slice(5, 7) !== "01" ? r.no_compare.first : null;
  let headline: string;
  if (total <= 0) headline = `Nothing${ctx.person ? ` for ${text(ctx.person)}` : ""} in ${r.year}.`;
  else if (!amounts) headline = `Every figure is a share of what was spent in ${r.year}.`;
  else {
    const average = r.per_month_cents != null ? `, about ${formatMoney(r.per_month_cents)} a month` : "";
    const late = average && lateStart && !r.running ? `, counted over 12 months; the first expense is from ${longDate(lateStart)}` : "";
    headline = `${who} ${formatMoney(total)} ${r.currency} in ${r.year}${r.running ? " so far" : ""}${average}${late}.`;
  }
  const before = r.running ? `in the same days of ${r.year - 1}` : `in ${r.year - 1}`;
  let compare = total > 0 ? noCompareText(r) : "";
  if (total > 0 && r.compare) {
    const { diff_cents: diff, total_cents: then } = r.compare;
    const by = share(Math.abs(diff), then);
    compare = diff === 0 ? `That is the same as ${before}.` : `That is ${amounts ? `${formatMoney(Math.abs(diff))} (${by})` : by} ${diff > 0 ? "more" : "less"} than ${before}.`;
  }
  const model: ReviewModel = { title: `Year in review ${r.year} – ${name}`, until: r.running ? `${r.year} so far, until ${longDate(r.until)}` : null, headline, compare, sections };
  if (total <= 0) return model;

  // ---- months ----
  const months = r.running ? r.months.filter((m) => m.key <= r.until.slice(0, 7)) : r.months;
  const monthRatios = ratios(months.map((m) => m.cents));
  add({
    key: "months",
    title: "Month by month",
    kind: "columns",
    sentence: r.highest && r.lowest ? `Highest in ${monthOf(r.highest.key)} (${figure(r.highest.cents)}), lowest in ${monthOf(r.lowest.key)} (${figure(r.lowest.cents)}).` : "",
    rows: months.map((m, i) => ({
      key: m.key,
      label: monthOf(m.key),
      value: figure(m.cents),
      short: amounts ? compactMoney(m.cents) : share(m.cents, total),
      mark: m.key === r.highest?.key || m.key === r.lowest?.key,
      ratio: monthRatios[i],
    })),
  });

  // ---- where it went, what changed ----
  const bars = (rows: { key: string; label: string; cents: number }[], note?: (i: number) => string | undefined): ReviewRow[] => {
    const lengths = ratios(rows.map((x) => x.cents));
    return rows.map((x, i) => ({ key: x.key, label: text(x.label), value: figure(x.cents), note: note?.(i), ratio: lengths[i] }));
  };
  const top = r.categories.slice(0, TOP_CATEGORIES);
  add({
    key: "categories",
    title: "Where it went",
    kind: "bars",
    sentence: top.length ? `Most went to ${text(top[0].label)}: ${share(top[0].cents, total)} of the year.` : "",
    rows: bars(top, (i) => part(top[i].cents)),
  });
  const moved = [...r.grew, ...r.shrank];
  const movedRatios = ratios(moved.map((c) => c.diff_cents ?? 0));
  const change = (c: (typeof moved)[number]): string => {
    const [diff, then] = [c.diff_cents ?? 0, c.compare_cents ?? 0];
    if (then <= 0) return "new";
    if (c.cents === 0) return "none this year";
    return `${diff > 0 ? "+" : "−"}${share(Math.abs(diff), then)}`;
  };
  const [up, down] = [r.grew[0], r.shrank[0]];
  add({
    key: "changes",
    title: `Compared with ${r.running ? "the same days of " : ""}${r.year - 1}`,
    kind: "bars",
    sentence: [up && `${text(up.label)} grew most`, down && `${text(down.label)} shrank most`].filter(Boolean).join(", ") + ".",
    rows: moved.map((c, i) => {
      const diff = c.diff_cents ?? 0;
      return {
        key: c.key,
        label: text(c.label),
        value: amounts ? `${diff > 0 ? "+" : ""}${formatMoney(diff)}` : change(c),
        note: amounts ? change(c) : undefined,
        ratio: movedRatios[i],
      };
    }),
  });

  // ---- people ----
  const people = r.people.filter((p) => p.spent_cents > 0);
  const kinds = (p: (typeof people)[number]) => (amounts ? [formatMoney(p.shared_cents), formatMoney(p.personal_cents)] : shareParts([p.shared_cents, p.personal_cents], total));
  const alone = people.length === 1 ? shareParts([people[0].shared_cents, people[0].personal_cents], total) : [];
  const peopleRatios = ratios(people.map((p) => p.spent_cents));
  add({
    key: "people",
    title: "Per person",
    kind: "bars",
    sentence: people.length > 1 ? `${people.map((p) => `${text(p.label)} ${share(p.spent_cents, total)}`).join(", ")}.` : alone.length ? `${alone[0]} shared, ${alone[1]} personal.` : "",
    rows: people.map((p, i) => ({
      key: String(p.person),
      label: text(p.label),
      value: figure(p.spent_cents),
      note: `Shared ${kinds(p)[0]} · Personal ${kinds(p)[1]}`,
      slot: p.color_slot,
      ratio: peopleRatios[i],
    })),
  });

  // ---- trips ----
  const best = r.trips.find((t) => t.key === r.top_trip);
  const tripsTotal = amounts ? `${formatMoney(r.trips_total_cents)} together` : `${share(r.trips_total_cents, total)} of the year`;
  add({
    key: "trips",
    title: "Trips",
    kind: "bars",
    sentence: `${plural(r.trips.length, "trip")}, ${tripsTotal}.${r.trips.length > 1 && best ? ` ${text(best.label)} cost most.` : ""}`,
    rows: bars(r.trips, (i) => {
      const t = r.trips[i];
      const days = plural(t.days ?? 1, "day");
      return amounts ? `${days} · ${formatMoney(t.per_day_cents ?? 0)} a day` : days;
    }),
  });

  // ---- shops ----
  const noTrips = ctx.home ? " Trips not included." : "";
  const byMoney = r.shops_by_money;
  add({
    key: "shops-money",
    title: "Top shops by money",
    kind: "bars",
    sentence: byMoney.length ? `Most money went to ${text(byMoney[0].label)}.${noTrips}` : "",
    rows: bars(byMoney, (i) => plural(byMoney[i].count ?? 0, "visit")),
  });
  const byVisits = r.shops_by_visits;
  const visitRatios = ratios(byVisits.map((s) => s.count ?? 0));
  add({
    key: "shops-visits",
    title: "Top shops by visits",
    kind: "bars",
    sentence: byVisits.length ? `You went most often to ${text(byVisits[0].label)}: ${plural(byVisits[0].count ?? 0, "visit")}.${noTrips}` : "",
    rows: byVisits.map((s, i) => ({ key: s.key, label: text(s.label), value: plural(s.count ?? 0, "visit"), note: figure(s.cents), ratio: visitRatios[i] })),
  });

  // ---- recurring ----
  if (r.fixed_cents > 0 || r.subscriptions) {
    const active = r.subscriptions;
    const now = active ? ` ${plural(active.count, "active rule")} ${active.count === 1 ? "comes" : "come"} to ${amounts ? `${formatMoney(active.per_year_cents)} a year` : `${share(active.per_year_cents, total)} of this year’s spending`}.` : "";
    const fixed = r.fixed_cents > 0 ? `Recurring rules cost ${amounts ? `${formatMoney(r.fixed_cents)}, ` : ""}${share(r.fixed_cents, total)} of the year.` : `No recurring expense in ${r.year} yet.`;
    const parts = [
      { key: "fixed", label: "Recurring", cents: r.fixed_cents },
      { key: "flexible", label: "Everything else", cents: r.flexible_cents },
    ];
    add({ key: "recurring", title: "Subscriptions and recurring", kind: "bars", sentence: fixed + now, rows: bars(parts, (i) => part(parts[i].cents)) });
  }

  // ---- biggest expenses ----
  const biggest = r.top_expenses.map((e) => ({ ...e, label: e.label || e.category || "Expense" }));
  add({
    key: "expenses",
    title: "Biggest expenses",
    kind: "bars",
    sentence: biggest.length ? `The biggest was ${text(biggest[0].label)} on ${longDate(biggest[0].date ?? r.from)}.` : "",
    rows: bars(biggest, (i) => `${shortDate(biggest[i].date ?? r.from)} · ${text(biggest[i].category ?? "")}`),
  });
  return model;
}

/** "year-in-review-2025-life.png", from the model's (already masked) title. */
export function reviewFileName(model: ReviewModel): string {
  const slug = model.title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  return `${slug}.png`;
}
