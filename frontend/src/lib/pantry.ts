/**
 * What is at home (094, ADR 042), pure. The server keeps one row per pack; what a change does there is predicted here,
 * so that both lists are right without a connection too.
 */
import type { components } from "../api/types";
import { localToday, shortDay } from "./dates";
import { AMOUNT_MAX, amountText, applyChanges, clean, nameKey, NO_AMOUNT, type Amount, type Change, type Section, type ShoppingItem } from "./shopping";

export type Pack = components["schemas"]["PantryItem"];
export type PantryData = components["schemas"]["Pantry"];
export type Typical = components["schemas"]["TypicalDays"];
export type Place = Pack["place"];

/** In the order of the page. */
export const PLACES: [Place, string][] = [
  ["fridge", "Fridge"],
  ["freezer", "Freezer"],
  ["cupboard", "Cupboard"],
];

// ---- changes ----

/** A line of a finished shopping on its way home. */
export interface Arrival extends Partial<Amount> {
  item: string;
  items: string[];
  name: string;
  /** Only when somebody chose it: the group then remembers it for the product. */
  place?: Place;
  best_before?: string | null;
}
interface PackValues extends Partial<Amount> {
  name: string;
  place?: Place;
  best_before?: string | null;
}
/** What the server takes (`pantry/services/pantry.py`), without the id. `on` is the day on this device. */
export type PantryChange =
  | { type: "finish"; items: string[]; on: string; put: Arrival[] }
  | ({ type: "put"; item: string; on: string } & PackValues)
  | { type: "used_up"; items: string[]; item: string; on: string }
  | { type: "relist"; items: string[]; item: string }
  | { type: "back" | "pantry_remove"; items: string[] }
  | ({ type: "left"; items: string[]; on: string; little?: boolean } & Partial<Amount>)
  | { type: "opened"; items: string[]; opened_on: string | null; on: string }
  | { type: "seen"; items: string[]; on: string }
  | ({ type: "pantry_edit"; items: string[]; on: string; little?: boolean } & PackValues)
  | { type: "product"; name: string; food?: boolean; always_have?: boolean };
export type AnyChange = Change | PantryChange;

export interface Recorded {
  change: AnyChange;
  /** Rows, or packs, that come back and that the server's last answer may not have any more. */
  seen?: ShoppingItem[];
  packs?: Pack[];
}

/** What the app of 093 does not know. Those changes are stored so that it does not see them (`shoppingQueue.ts`). */
const NEW_IN_094 = new Set<AnyChange["type"]>(["put", "used_up", "relist", "back", "pantry_remove", "left", "opened", "seen", "pantry_edit", "product"]);
export const isNewIn094 = (c: AnyChange): boolean => NEW_IN_094.has(c.type);

// ---- where a product belongs ----

export interface About {
  section: Section;
  food: boolean;
  place: Place;
}
/** A product this device knows nothing about. The server knows words, and has the last one. */
export const UNKNOWN: About = { section: "other", food: true, place: "cupboard" };

/** What is known here about products: the lists and the suggestions, newest last. Lists saved by 093 have no food and place. */
export function knowledge(...lists: readonly (readonly (Pick<ShoppingItem, "name" | "section"> & { food?: boolean; place?: Place })[])[]): (key: string) => About {
  const known = new Map<string, About>();
  for (const list of lists) for (const r of list) known.set(nameKey(r.name), { section: r.section, food: r.food ?? true, place: r.place ?? "cupboard" });
  return (key) => known.get(key) ?? UNKNOWN;
}

/** What somebody in the group marked. */
export const markOf = (pantry: PantryData | undefined, key: string) => pantry?.products.find((p) => nameKey(p.name) === key);
/** The group's word, else the section's. */
export const isFood = (pantry: PantryData | undefined, key: string, about: About): boolean => markOf(pantry, key)?.food ?? about.food;

// ---- the prediction ----

interface Local extends Pack {
  gone?: "used up" | "removed";
  listed?: boolean;
  /** The rows of the list it came home in. */
  rows?: string[];
}
export interface Both {
  items: ShoppingItem[];
  pantry?: PantryData;
}

const amountOf = (c: Partial<Amount>): Amount => ({ amount_milli: c.amount_milli ?? null, unit: c.unit ?? "" });

function sum(rows: readonly ShoppingItem[]): Amount {
  const [{ unit }] = rows;
  if (unit === "" || rows.some((r) => r.unit !== unit)) return NO_AMOUNT;
  return { amount_milli: Math.min(rows.reduce((n, r) => n + (r.amount_milli ?? 0), 0), AMOUNT_MAX), unit };
}

/**
 * Both lists with these changes carried out, as the server will do it: the same cases run against both (093_changes.json,
 * 094_changes.json). Applying a change twice gives the same. Without a pantry only the list is predicted.
 */
export function applyAll({ items, pantry }: Both, changes: readonly Recorded[], about: (key: string) => About = () => UNKNOWN): Both {
  const forList: { change: Change; seen?: readonly ShoppingItem[] }[] = [];
  // From the beginning each time: `applyChanges` forgets what it took off the list, and an untick may bring it back.
  const list = () => applyChanges(items, forList, (key) => about(key).section);
  if (!pantry) {
    for (const { change: c, seen } of changes) if (c.type === "finish" || !isNewIn094(c)) forList.push({ change: c as Change, seen });
    return { items: list() };
  }
  const packs: Local[] = pantry.items.map((p) => ({ ...p }));
  let products = pantry.products;
  const mark = (key: string) => products.find((p) => nameKey(p.name) === key);
  const arrive = (uid: string, v: PackValues, on: string, amount: Amount, rows?: string[]) => {
    if (packs.some((p) => p.uid === uid)) return;
    const name = clean(v.name);
    const { section, place } = about(nameKey(name));
    packs.push({ uid, name, ...amount, little: false, place: v.place ?? place, best_before: v.best_before ?? null, since: on, opened_on: null, touched_on: null, section, rows });
  };
  const listAgain = (from: Local[], item: string) => {
    if (from.length === 0 || from.some((p) => p.listed)) return;
    for (const p of from) p.listed = true;
    const { name } = from[from.length - 1];
    if (!list().some((r) => nameKey(r.name) === nameKey(name))) forList.push({ change: { type: "add", item, name } });
  };

  for (const { change: c, seen, packs: back } of changes) {
    for (const p of back ?? []) if (!packs.some((x) => x.uid === p.uid)) packs.push({ ...p, gone: "used up" });
    const named = "items" in c ? packs.filter((p) => c.items.includes(p.uid)) : [];
    const there = named.filter((p) => !p.gone);
    switch (c.type) {
      case "finish": {
        const ticked = new Map(list().flatMap((r) => (r.ticked && c.items.includes(r.uid) ? [[r.uid, r] as const] : [])));
        for (const a of "put" in c ? c.put : []) {
          const rows = a.items.flatMap((uid) => ticked.get(uid) ?? []);
          for (const r of rows) ticked.delete(r.uid);
          const key = nameKey(a.name);
          if (rows.length === 0 || !(mark(key)?.food ?? about(key).food)) continue;
          arrive(a.item, a, (c as { on: string }).on, rows.length === a.items.length ? amountOf(a) : sum(rows), rows.map((r) => r.uid));
        }
        forList.push({ change: { type: "finish", items: c.items } });
        break;
      }
      case "put":
        if (mark(nameKey(c.name))?.food !== false) arrive(c.item, c, c.on, amountOf(c));
        break;
      case "used_up": {
        for (const p of there) Object.assign(p, { gone: "used up", touched_on: c.on });
        const key = there.length > 0 ? nameKey(there[there.length - 1].name) : null;
        if (key !== null && mark(key)?.always_have && !packs.some((p) => !p.gone && nameKey(p.name) === key)) listAgain(there, c.item);
        break;
      }
      case "relist":
        listAgain(named.filter((p) => p.gone === "used up"), c.item);
        break;
      case "back":
        for (const p of named) Object.assign(p, { gone: undefined, listed: false });
        break;
      case "left":
        for (const p of there) Object.assign(p, amountOf(c), { little: c.little ?? false, touched_on: c.on });
        break;
      case "opened":
        for (const p of there) Object.assign(p, { opened_on: c.opened_on && p.opened_on && p.opened_on < c.opened_on ? p.opened_on : c.opened_on, touched_on: c.on });
        break;
      case "seen":
        for (const p of there) p.touched_on = c.on;
        break;
      case "pantry_edit": {
        const [first, ...others] = there;
        if (first) {
          const same = nameKey(first.name) === nameKey(c.name);
          Object.assign(first, amountOf(c), { name: clean(c.name), little: c.little ?? false, place: c.place ?? first.place, best_before: c.best_before ?? null, touched_on: c.on });
          if (!same) first.section = about(nameKey(c.name)).section;
        }
        for (const p of others) p.gone = "removed";
        break;
      }
      case "pantry_remove":
        for (const p of there) p.gone = "removed";
        break;
      case "product": {
        const key = nameKey(c.name);
        const now = { food: null, always_have: false, ...mark(key), name: clean(c.name) };
        products = [...products.filter((p) => nameKey(p.name) !== key), { ...now, food: c.food ?? now.food, always_have: c.always_have ?? now.always_have }];
        if (c.food === false) for (const p of packs) if (!p.gone && nameKey(p.name) === key) p.gone = "removed";
        break;
      }
      case "section":
        for (const p of packs) if (nameKey(p.name) === nameKey(c.name)) p.section = c.section;
        forList.push({ change: c });
        break;
      default: {
        forList.push({ change: c, seen });
        if (c.type !== "untick") break;
        // Not bought after all, so it is not at home either, unless somebody has done something with it.
        for (const p of packs.filter((x) => !x.gone && x.rows?.some((uid) => c.items.includes(uid)))) {
          p.rows = p.rows!.filter((uid) => !c.items.includes(uid));
          if (p.rows.length === 0 && p.touched_on === null) p.gone = "removed";
        }
      }
    }
  }
  const shown = packs.filter((p) => !p.gone).map(({ gone: _, listed: __, rows: ___, ...p }) => p);
  const marked = products.filter((p) => p.always_have || p.food !== null).sort((a, b) => (nameKey(a.name) < nameKey(b.name) ? -1 : 1));
  return { items: list(), pantry: { ...pantry, items: shown, products: marked } };
}

// ---- lines ----

/** What one line of the page shows: a pack, or "have it" of one product in one place. */
export interface PackLine extends Pack {
  /** Stays the same while the pack changes. */
  id: string;
  packs: Pack[];
}
export const packUids = (l: Pick<PackLine, "packs">): string[] => l.packs.map((p) => p.uid);

/** Packs are never summed. Only rows that say nothing but "have it" are one line, which shows the newest of them. */
export function toPackLines(packs: readonly Pack[]): PackLine[] {
  const lines = new Map<string, PackLine>();
  for (const p of packs) {
    const plain = p.amount_milli === null && p.best_before === null;
    const id = plain ? `${p.place} ${nameKey(p.name)}` : p.uid;
    lines.set(id, { ...p, id, packs: [...(lines.get(id)?.packs ?? []), p] });
  }
  return [...lines.values()].sort((a, b) => nameKey(a.name).localeCompare(nameKey(b.name)));
}

/** "500 g", "little left", or "" */
export const howMuch = (p: Pick<Pack, "little" | keyof Amount>): string => (p.little ? "little left" : amountText(p));

/** What is left after "Half left", or null when there is nothing to halve. Pieces stay whole, rounded up, down to half of one. */
export function half(p: Amount): Amount | null {
  if (p.amount_milli === null) return null;
  const whole = p.unit === "piece" && p.amount_milli > 1_000;
  const amount_milli = whole ? Math.ceil(p.amount_milli / 2_000) * 1_000 : Math.ceil(p.amount_milli / 2);
  return { amount_milli, unit: p.unit };
}

// ---- dates ----

/** Calendar days from one date to another: never a number of hours, because a clock change has 23 or 25. */
export function addDays(date: string, days: number): string {
  const [y, m, d] = date.split("-").map(Number);
  return localToday(new Date(y, m - 1, d + days));
}

export interface UseBy {
  date: string;
  /** False only for the date that somebody typed. Everything else has to be called an estimate. */
  estimate: boolean;
}

/** The one rule for the date of a pack; the days come from the server (`pantry/services/typical.py`). */
export function useBy(p: Pick<Pack, "place" | "section" | "best_before" | "since" | "opened_on">, typical: readonly Typical[]): UseBy | null {
  const days = typical.find((t) => t.section === p.section);
  const found: UseBy[] = [];
  if (p.best_before) found.push({ date: p.best_before, estimate: false });
  else if (days) found.push({ date: addDays(p.since, days[p.place]), estimate: true });
  if (days && p.opened_on && p.place !== "freezer") found.push({ date: addDays(p.opened_on, days.opened), estimate: true });
  // On the same day the typed one is shown: it was first in, and a later one has to be earlier.
  return found.reduce<UseBy | null>((best, f) => (best && best.date <= f.date ? best : f), null);
}

export const SOON_DAYS = 3;
export const isSoon = (by: UseBy | null, today: string): boolean => by !== null && by.date <= addDays(today, SOON_DAYS);

/** Never a word about whether something can still be eaten. */
export function useByText(by: UseBy, today: string): string {
  const day = by.date.slice(0, 4) === today.slice(0, 4) ? shortDay(by.date) : `${shortDay(by.date)} ${by.date.slice(0, 4)}`;
  const past = by.date < today;
  if (by.estimate) return past ? `Estimate: was about ${day}` : `Estimate: about ${day}`;
  return past ? `Best before was ${day}` : `Best before ${day}`;
}

// ---- "Still there?" ----

export const ASK_AT_MOST = 5;
const QUIET_DAYS: Record<Place, number> = { fridge: 21, freezer: 90, cupboard: 90 };

/** Nobody added, changed or confirmed them for long; the longest first. */
export function stillThere(lines: readonly PackLine[], today: string): PackLine[] {
  const last = (l: PackLine) => l.touched_on ?? l.since;
  return lines
    .filter((l) => addDays(last(l), QUIET_DAYS[l.place]) <= today)
    .sort((a, b) => (last(a) < last(b) ? -1 : last(a) > last(b) ? 1 : 0))
    .slice(0, ASK_AT_MOST);
}
