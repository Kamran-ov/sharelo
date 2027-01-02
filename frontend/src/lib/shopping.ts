/**
 * The shared shopping list (093, ADR 041), pure. The server keeps one row per adding and never a sum; lines are made
 * here, because they have to be right without a connection too, together with changes the server has not seen.
 */
import type { components } from "../api/types";

type ServerItem = components["schemas"]["ShoppingItem"];
/** `food` and `place` (094) are missing in a list that the app of 093 saved, and in a row that is only predicted. */
export type ShoppingItem = Omit<ServerItem, "food" | "place"> & Partial<Pick<ServerItem, "food" | "place">>;
export type ShoppingListData = components["schemas"]["ShoppingList"];
export type Suggestion = components["schemas"]["ShoppingSuggestion"];
export type Section = components["schemas"]["ShopSectionEnum"];
/** g, ml or piece; "" = no amount. */
export type Unit = ShoppingItem["unit"];

/** In the order of a shop, as `pantry.models.Section`. */
export const SECTIONS: [Section, string][] = [
  ["produce", "Fruit & vegetables"],
  ["bakery", "Bakery"],
  ["dairy", "Dairy & eggs"],
  ["meat", "Meat & fish"],
  ["frozen", "Frozen"],
  ["dry", "Dry goods & cans"],
  ["snacks", "Sweets & snacks"],
  ["drinks", "Drinks"],
  ["household", "Household"],
  ["care", "Personal care"],
  ["baby", "Baby & pets"],
  ["other", "Other"],
];

/** One product under every spelling: the same rule as `pantry/services/names.py` (shared cases: 093_name_keys.json). */
export const nameKey = (name: string): string => clean(name.toLowerCase().normalize("NFKD").replace(/\p{Mn}/gu, ""));
export const clean = (text: string): string => text.trim().replace(/\s+/g, " ");

// ---- amounts ----

/** What a person types, and how many thousandths of the family's smallest unit one of it is. */
export const TYPED_UNITS = {
  piece: { unit: "piece", milli: 1_000, label: "pcs" },
  g: { unit: "g", milli: 1_000, label: "g" },
  kg: { unit: "g", milli: 1_000_000, label: "kg" },
  ml: { unit: "ml", milli: 1_000, label: "ml" },
  cl: { unit: "ml", milli: 10_000, label: "cl" },
  dl: { unit: "ml", milli: 100_000, label: "dl" },
  l: { unit: "ml", milli: 1_000_000, label: "l" },
} as const satisfies Record<string, { unit: Unit; milli: number; label: string }>;
export type TypedUnit = keyof typeof TYPED_UNITS;
export const AMOUNT_MAX = 999_999_999;

export interface Amount {
  amount_milli: number | null;
  unit: Unit;
}
export const NO_AMOUNT: Amount = { amount_milli: null, unit: "" };

/** "1,5" kg → 1,500,000 thousandths of a gram; null when it is no amount, or finer or more than can be stored. */
export function readAmount(text: string, typed: TypedUnit): Amount | null {
  const found = /^(\d{1,9})(?:[.,](\d{1,6}))?$/.exec(text.trim());
  if (!found) return null;
  const { unit, milli } = TYPED_UNITS[typed];
  const fraction = (found[2] ?? "").replace(/0+$/, "");
  const scaled = Number(found[1] + fraction) * milli;
  const parts = 10 ** fraction.length;
  if (scaled % parts !== 0) return null;
  const amount = scaled / parts;
  return amount > 0 && amount <= AMOUNT_MAX ? { amount_milli: amount, unit } : null;
}

/** An amount as the fields show it: 1,500,000 g → "1.5" kg. */
export function showAmount({ amount_milli: milli, unit }: Amount): { text: string; typed: TypedUnit } | null {
  if (milli === null || unit === "") return null;
  const typed: TypedUnit = unit !== "piece" && milli >= 1_000_000 ? (unit === "g" ? "kg" : "l") : unit;
  const size = TYPED_UNITS[typed].milli;
  const rest = String(milli % size)
    .padStart(String(size).length - 1, "0")
    .replace(/0+$/, "");
  return { text: `${Math.trunc(milli / size)}${rest ? `.${rest}` : ""}`, typed };
}

/** "1.5 kg", "500 g", "6 pcs", or "" */
export function amountText(a: Amount): string {
  const shown = showAmount(a);
  if (!shown) return "";
  return `${shown.text} ${shown.typed === "piece" && shown.text === "1" ? "pc" : TYPED_UNITS[shown.typed].label}`;
}

// ---- changes ----

interface Values extends Amount {
  name: string;
  note: string;
}
/** What the server takes (`pantry/services/shopping.py`), without the id. */
export type Change =
  | ({ type: "add"; item: string } & Partial<Values> & Pick<Values, "name">)
  | ({ type: "edit"; items: string[] } & Partial<Values> & Pick<Values, "name">)
  | { type: "tick" | "untick" | "remove" | "restore" | "finish"; items: string[] }
  | { type: "section"; name: string; section: Section };

interface Local extends ShoppingItem {
  gone?: "removed" | "finished";
}

/**
 * The list with these changes carried out, as the server will do it: the same cases run against both
 * (093_changes.json). Applying a change twice gives the same list, so it does not matter whether the server's answer
 * already has it. `seen`: rows a change brings back that the server's last list does not have any more.
 */
export function applyChanges(items: readonly ShoppingItem[], changes: readonly { change: Change; seen?: readonly ShoppingItem[] }[], sectionOf: (key: string) => Section = () => "other"): ShoppingItem[] {
  let rows: Local[] = items.map((r) => ({ ...r }));
  for (const { change: c, seen } of changes) {
    if (c.type === "section") {
      const key = nameKey(c.name);
      rows = rows.map((r) => (nameKey(r.name) === key ? { ...r, section: c.section } : r));
      continue;
    }
    const values = (v: Partial<Values> & Pick<Values, "name">): Values => ({ name: clean(v.name), amount_milli: v.amount_milli ?? null, unit: v.unit ?? "", note: clean(v.note ?? "") });
    const sectionFor = (name: string) => rows.find((r) => nameKey(r.name) === nameKey(name))?.section ?? sectionOf(nameKey(name));
    if (c.type === "add") {
      if (!rows.some((r) => r.uid === c.item)) rows.push({ uid: c.item, ...values(c), ticked: false, section: sectionFor(c.name) });
      continue;
    }
    if (c.type === "restore") for (const r of seen ?? []) if (!rows.some((x) => x.uid === r.uid)) rows.push({ ...r, gone: "removed" });
    const named = rows.filter((r) => c.items.includes(r.uid));
    if (c.type === "edit") {
      const live = named.filter((r) => !r.gone);
      const open = live.filter((r) => !r.ticked);
      const [first, ...others] = open.length > 0 ? open : live;
      if (first) Object.assign(first, { section: sectionFor(c.name) }, values(c));
      for (const r of others) r.gone = "removed";
      continue;
    }
    for (const r of named) {
      if (c.type === "tick" && r.gone !== "finished") Object.assign(r, { ticked: true, gone: undefined });
      if (c.type === "untick" && r.ticked) Object.assign(r, { ticked: false, gone: undefined });
      if (c.type === "remove" && !r.ticked) r.gone = "removed";
      if (c.type === "restore" && r.gone === "removed") r.gone = undefined;
      if (c.type === "finish" && r.ticked) r.gone = "finished";
    }
  }
  return rows.filter((r) => !r.gone).map(({ gone: _, ...r }) => r);
}

// ---- lines ----

export interface Line extends Amount {
  /** Stays the same while the amount changes. */
  id: string;
  name: string;
  /** Every different note of its rows. */
  note: string;
  ticked: boolean;
  section: Section;
  /** The rows it is made of, as the person sees them now. */
  items: ShoppingItem[];
}

/** Rows of one product and one unit family are one line; open and ticked ones are never mixed. */
export function toLines(items: readonly ShoppingItem[]): Line[] {
  const found = new Map<string, Line>();
  for (const r of items) {
    const id = `${r.ticked ? "done" : "open"} ${r.unit} ${nameKey(r.name)}`;
    const line = found.get(id);
    if (!line) {
      found.set(id, { id, name: r.name, amount_milli: r.amount_milli, unit: r.unit, note: r.note, ticked: r.ticked, section: r.section, items: [r] });
      continue;
    }
    line.items.push(r);
    if (r.amount_milli !== null) line.amount_milli = (line.amount_milli ?? 0) + r.amount_milli;
    line.note = [...new Set(line.items.map((x) => x.note).filter(Boolean))].join(" · ");
  }
  return [...found.values()];
}

export const uids = (line: Pick<Line, "items">): string[] => line.items.map((r) => r.uid);

export function bySection(lines: readonly Line[]): { section: Section; label: string; lines: Line[] }[] {
  return SECTIONS.map(([section, label]) => ({ section, label, lines: lines.filter((l) => l.section === section) })).filter((g) => g.lines.length > 0);
}

export const lineText = (l: Pick<Line, "name" | keyof Amount>): string => [l.name, amountText(l)].filter(Boolean).join(", ");
