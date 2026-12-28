/**
 * Expense search and filters (032). The URL is the only state: the search field, the Filters
 * sheet, a removed chip, the back button and Insights links all read and write the same query
 * string, so they cannot disagree. Money is integer cents; dates are local calendar days.
 */
import { SPLIT_LABELS } from "./expenseRows";
import { formatMoney } from "./money";

export type Source = "manual" | "bank" | "splitwise" | "recurring";
export const SOURCES: { value: Source; label: string }[] = [
  { value: "manual", label: "Manual" },
  { value: "bank", label: "Bank" },
  { value: "splitwise", label: "Splitwise" },
  { value: "recurring", label: "Recurring" },
];

/** 057: the six stored split types (FACTS "split_type enum"), with the table's labels. */
export const SPLIT_TYPES = ["equal", "personal", "full_for_other", "percentage", "exact", "shares"] as const;
export type SplitType = (typeof SPLIT_TYPES)[number];
export const SPLIT_TYPE_LABELS = SPLIT_LABELS as Record<SplitType, string>;

export interface Filters {
  q?: string;
  from?: string;
  to?: string;
  category?: number;
  merchant?: string;
  shop?: string; // the shop's display label (Top shops); never sent to the API
  payer?: number;
  min?: number; // cents
  max?: number; // cents
  source?: Source;
  splitTypes?: SplitType[]; // 057: any of these; sent as split_type=a,b
  home?: boolean; // include linked trips: read home/expenses/
  // 063: the filters behind an Insights number. People are member ids, on the Home list profile ids.
  shareOf?: number; // has a share > 0
  kind?: "personal" | "shared"; // exactly one person has a share / more than one
  group?: number; // Home list only: this one group's rows
  ourPaid?: boolean; // Home list only: paid by the household
  hasReceipt?: boolean; // 070: `receipt=1` in the page's address, `has_receipt=1` for the API; both on purpose
}

const DATE = /^\d{4}-\d{2}-\d{2}$/;
const int = (v: string | null) => (v !== null && /^\d+$/.test(v) ? Number(v) : undefined);

export function fromSearch(p: URLSearchParams): Filters {
  const f: Filters = {};
  const q = p.get("q")?.trim();
  if (q) f.q = q;
  for (const k of ["from", "to"] as const) {
    const v = p.get(k);
    if (v && DATE.test(v)) f[k] = v;
  }
  const category = int(p.get("category"));
  if (category !== undefined) f.category = category;
  const merchant = p.get("merchant");
  if (merchant) {
    f.merchant = merchant;
    const shop = p.get("shop");
    if (shop) f.shop = shop;
  }
  const payer = int(p.get("payer"));
  if (payer !== undefined) f.payer = payer;
  const min = int(p.get("min_amount"));
  if (min !== undefined) f.min = min;
  const max = int(p.get("max_amount"));
  if (max !== undefined) f.max = max;
  const source = p.get("source");
  if (SOURCES.some((s) => s.value === source)) f.source = source as Source;
  const splits = (p.get("split_type") ?? "").split(",").filter((t): t is SplitType => (SPLIT_TYPES as readonly string[]).includes(t));
  if (splits.length) f.splitTypes = SPLIT_TYPES.filter((t) => splits.includes(t));
  if (p.get("home") === "1") f.home = true;
  const shareOf = int(p.get("share_of"));
  if (shareOf !== undefined) f.shareOf = shareOf;
  const kind = p.get("kind");
  if (kind === "personal" || kind === "shared") f.kind = kind;
  if (p.get("receipt") === "1") f.hasReceipt = true;
  if (f.home) {
    const group = int(p.get("group"));
    if (group !== undefined) f.group = group;
    if (p.get("our_paid") === "1") f.ourPaid = true;
  }
  return f;
}

/** The page URL's query (everything, including the shop label and the Home switch). */
export function toSearch(f: Filters): URLSearchParams {
  const p = apiParams(f);
  if (f.hasReceipt) {
    p.delete("has_receipt");
    p.set("receipt", "1");
  }
  if (f.merchant && f.shop) p.set("shop", f.shop);
  if (f.home) p.set("home", "1");
  return p;
}

/** The API query: only what the server filters on. */
export function apiParams(f: Filters): URLSearchParams {
  const p = new URLSearchParams();
  if (f.q) p.set("q", f.q);
  if (f.from) p.set("from", f.from);
  if (f.to) p.set("to", f.to);
  if (f.category !== undefined) p.set("category", String(f.category));
  if (f.merchant) p.set("merchant", f.merchant);
  if (f.payer !== undefined) p.set("payer", String(f.payer));
  if (f.min !== undefined) p.set("min_amount", String(f.min));
  if (f.max !== undefined) p.set("max_amount", String(f.max));
  if (f.source) p.set("source", f.source);
  if (f.splitTypes?.length) p.set("split_type", f.splitTypes.join(","));
  if (f.shareOf !== undefined) p.set("share_of", String(f.shareOf));
  if (f.kind) p.set("kind", f.kind);
  if (f.hasReceipt) p.set("has_receipt", "1");
  if (f.home && f.group !== undefined) p.set("group", String(f.group));
  if (f.home && f.ourPaid) p.set("our_paid", "1");
  return p;
}

/** Any filter that narrows the list (the Home switch alone widens it, still a "search"). */
export const hasFilters = (f: Filters) => Object.keys(f).some((k) => k !== "shop");

export type DatePreset = "this_month" | "last_month" | "this_year" | "last_year";
export const DATE_PRESETS: { value: DatePreset; label: string }[] = [
  { value: "this_month", label: "This month" },
  { value: "last_month", label: "Last month" },
  { value: "this_year", label: "This year" },
  { value: "last_year", label: "Last year" },
];

const pad = (n: number) => String(n).padStart(2, "0");
const lastDay = (y: number, m: number) => new Date(y, m, 0).getDate(); // m is 1-based

/** `today` is `localToday()` (the local calendar day); string arithmetic only, never UTC. */
export function presetRange(preset: DatePreset, today: string): { from: string; to: string } {
  const y = Number(today.slice(0, 4));
  const m = Number(today.slice(5, 7));
  switch (preset) {
    case "this_month":
      return { from: `${y}-${pad(m)}-01`, to: `${y}-${pad(m)}-${pad(lastDay(y, m))}` };
    case "last_month": {
      const [py, pm] = m === 1 ? [y - 1, 12] : [y, m - 1];
      return { from: `${py}-${pad(pm)}-01`, to: `${py}-${pad(pm)}-${pad(lastDay(py, pm))}` };
    }
    case "this_year":
      return { from: `${y}-01-01`, to: `${y}-12-31` };
    case "last_year":
      return { from: `${y - 1}-01-01`, to: `${y - 1}-12-31` };
  }
}

/** Which preset a range is, if any (the sheet highlights it). */
export function presetOf(f: Filters, today: string): DatePreset | null {
  for (const { value } of DATE_PRESETS) {
    const r = presetRange(value, today);
    if (r.from === f.from && r.to === f.to) return value;
  }
  return null;
}

export interface FilterChip {
  key: string;
  label: string;
  remove: (keyof Filters)[];
}

export interface ChipNames {
  category: (id: number) => string | undefined;
  payer: (id: number) => string | undefined;
  group?: (id: number) => string | undefined;
}

function dateLabel(f: Filters, today: string): string {
  const preset = presetOf(f, today);
  if (preset) return DATE_PRESETS.find((p) => p.value === preset)!.label;
  if (f.from && f.to) {
    const year = f.from.slice(0, 4);
    if (f.from === `${year}-01-01` && f.to === `${year}-12-31`) return year;
    return `${f.from} – ${f.to}`;
  }
  return f.from ? `From ${f.from}` : `Until ${f.to}`;
}

const KIND_CHIP = { personal: "Personal", shared: "Shared" } as const;

export function chips(f: Filters, names: ChipNames, today: string): FilterChip[] {
  const out: FilterChip[] = [];
  if (f.q) out.push({ key: "q", label: `“${f.q}”`, remove: ["q"] });
  if (f.merchant) out.push({ key: "merchant", label: `Shop: ${f.shop || f.merchant}`, remove: ["merchant", "shop"] });
  if (f.from || f.to) out.push({ key: "date", label: dateLabel(f, today), remove: ["from", "to"] });
  if (f.category !== undefined) out.push({ key: "category", label: names.category(f.category) ?? "Category", remove: ["category"] });
  if (f.payer !== undefined) out.push({ key: "payer", label: `Paid by ${names.payer(f.payer) ?? "?"}`, remove: ["payer"] });
  if (f.min !== undefined && f.max !== undefined) out.push({ key: "amount", label: `${formatMoney(f.min)} – ${formatMoney(f.max)}`, remove: ["min", "max"] });
  else if (f.min !== undefined) out.push({ key: "amount", label: `≥ ${formatMoney(f.min)}`, remove: ["min"] });
  else if (f.max !== undefined) out.push({ key: "amount", label: `≤ ${formatMoney(f.max)}`, remove: ["max"] });
  if (f.source) out.push({ key: "source", label: SOURCES.find((s) => s.value === f.source)!.label, remove: ["source"] });
  if (f.splitTypes?.length) out.push({ key: "split", label: `Split: ${f.splitTypes.map((t) => SPLIT_TYPE_LABELS[t]).join(", ")}`, remove: ["splitTypes"] });
  if (f.shareOf !== undefined) out.push({ key: "share", label: `Share of ${names.payer(f.shareOf) ?? "?"}`, remove: ["shareOf"] });
  if (f.kind) out.push({ key: "kind", label: KIND_CHIP[f.kind], remove: ["kind"] });
  if (f.hasReceipt) out.push({ key: "receipt", label: "Has receipt", remove: ["hasReceipt"] });
  if (f.home && f.ourPaid) out.push({ key: "our_paid", label: "Paid by us", remove: ["ourPaid"] });
  if (f.home && f.group !== undefined) out.push({ key: "group", label: `Only ${names.group?.(f.group) ?? "one group"}`, remove: ["group"] });
  if (f.home) out.push({ key: "home", label: "With linked trips", remove: ["home", "group", "ourPaid"] });
  return out;
}

export function withoutChip(f: Filters, chip: FilterChip): Filters {
  const next = { ...f };
  for (const k of chip.remove) delete next[k];
  return next;
}

export interface SearchSummary {
  count: number;
  total_cents: number;
  our_share_cents: number;
  /** 057: the amount range's bounds over every filter but min/max (null = no row). */
  amount_min_cents?: number | null;
  amount_max_cents?: number | null;
  /** 063: set only with the matching filter. */
  share_of_cents?: number | null;
  payer_cents?: number | null;
  our_paid_cents?: number | null;
}

/** The slider's bounds: whole units of the currency, rounded outward so the extreme rows are
 *  always inside (amounts are positive cents, DB constraint `expense_amount_positive`). */
export function roundedBounds(min: number | null | undefined, max: number | null | undefined): { min: number; max: number } | null {
  if (min == null || max == null) return null;
  return { min: Math.floor(min / 100) * 100, max: Math.ceil(max / 100) * 100 };
}

/** 063: the figures a person filter is about, first on the result line: exactly the Insights
 *  number that opened the list. */
export function personFigures(s: SearchSummary, f: Filters, name: (id: number) => string | undefined): { key: string; label: string; cents: number }[] {
  const out = [];
  if (f.shareOf !== undefined && s.share_of_cents != null) out.push({ key: "share", label: `${name(f.shareOf) ?? "?"}’s share`, cents: s.share_of_cents });
  if (f.payer !== undefined && s.payer_cents != null) out.push({ key: "payer", label: `${name(f.payer) ?? "?"} paid`, cents: s.payer_cents });
  if (f.ourPaid && s.our_paid_cents != null) out.push({ key: "our_paid", label: "We paid", cents: s.our_paid_cents });
  return out;
}

/** "37 expenses · 1,840.20 · our share 920.10"; a solo group (036) says "my spending". */
export function resultLine(s: SearchSummary, solo = false, figures: { label: string; cents: number }[] = []): string {
  const n = s.count === 1 ? "1 expense" : `${s.count} expenses`;
  if (figures.length > 0) return [n, ...figures.map((p) => `${p.label} ${formatMoney(p.cents)}`), `of ${formatMoney(s.total_cents)} in total`].join(" · ");
  return `${n} · ${formatMoney(s.total_cents)} · ${solo ? "my spending" : "our share"} ${formatMoney(s.our_share_cents)}`;
}

/** 072: what the exported file will hold: the count and total of the list as it is filtered now. */
export function exportLine(s: SearchSummary, currency: string): string {
  return `${s.count === 1 ? "1 expense" : `${s.count.toLocaleString("en-US")} expenses`} · ${formatMoney(s.total_cents)} ${currency}, as listed`;
}

/** Insights → the main group's list with the same category and period. Trips spread into
 *  categories are Home-wide, so the list then includes linked trips and its "our share"
 *  equals the figure tapped. */
export function categoryListLink(mainGroupId: number, category: string | number, range: { from: string; to: string }, trips: "lines" | "spread"): string {
  const f: Filters = { category: Number(category), from: range.from, to: range.to, ...(trips === "spread" ? { home: true } : {}) };
  return `/g/${mainGroupId}/expenses?${toSearch(f).toString()}`;
}

/** The people a list can be filtered by: members, or on the Home list the household's profiles
 *  (the ids `payer` and `share_of` mean there). */
export function listPeople(members: { id: number; display_name: string; profile_id: number | null }[], home: boolean): { id: number; name: string }[] {
  if (!home) return members.map((m) => ({ id: m.id, name: m.display_name }));
  return members.flatMap((m) => (m.profile_id == null ? [] : [{ id: m.profile_id, name: m.display_name }]));
}

/** "Include linked trips" on or off: people are carried over by profile (dropped when the other
 *  list does not know them), and the Home-only filters go with Home. */
export function switchHome(f: Filters, home: boolean, members: { id: number; profile_id: number | null }[]): Filters {
  const map = (id: number | undefined) => {
    if (id === undefined) return undefined;
    return home ? (members.find((m) => m.id === id)?.profile_id ?? undefined) : members.find((m) => m.profile_id === id)?.id;
  };
  const next: Filters = { ...f, home: home || undefined, payer: map(f.payer), shareOf: map(f.shareOf) };
  if (!home) next.group = next.ourPaid = undefined;
  for (const k of Object.keys(next) as (keyof Filters)[]) if (next[k] === undefined) delete next[k];
  return next;
}
