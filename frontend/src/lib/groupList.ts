// Ticket 056: the groups list's search, filters, sort and sections, shared by the phone page, the
// desktop overview and the sidebar. The section of a row is the server's (`section`, one rule in
// `ledger/services/group_list.py`); this file only filters, orders and groups rows by it.

import type { GroupKind, GroupListRow, GroupSummary } from "../api";
import { foldText } from "./highlight";
import { kept } from "./demo";

/** A row as the list screens get it; the sidebar's rows may lack the list-only columns. */
export type ListRow = GroupSummary & Partial<Omit<GroupListRow, keyof GroupSummary>>;

export type Status = "open" | "settled";
export type Sort = "activity" | "name";

export interface GroupFilters {
  q: string;
  kind: GroupKind | null;
  year: number | null;
  status: Status | null;
  personal: boolean;
}

export const NO_FILTERS: GroupFilters = { q: "", kind: null, year: null, status: null, personal: false };

export const KIND_LABEL: Record<GroupKind, string> = { home: "Home", trip: "Trip", other: "Other" };
/** The types a group can have, in settings and when it is made. */
export const KINDS = Object.keys(KIND_LABEL) as GroupKind[];

/** The URL is the only state of the phone and overview filters (as 032's expense filters). */
export function parseGroupFilters(p: URLSearchParams): GroupFilters {
  const kind = p.get("kind");
  const year = p.get("year");
  const status = p.get("status");
  return {
    q: p.get("q") ?? "",
    kind: KINDS.includes(kind as GroupKind) ? (kind as GroupKind) : null,
    year: year && /^\d{4}$/.test(year) ? Number(year) : null,
    status: status === "open" || status === "settled" ? status : null,
    personal: p.get("personal") === "1",
  };
}

export function groupFiltersQuery(f: GroupFilters): URLSearchParams {
  const p = new URLSearchParams();
  if (f.q.trim()) p.set("q", f.q);
  if (f.kind) p.set("kind", f.kind);
  if (f.year !== null) p.set("year", String(f.year));
  if (f.status) p.set("status", f.status);
  if (f.personal) p.set("personal", "1");
  return p;
}

/** How many filters other than the name search are on (the Filters button's badge). */
export function activeFilterCount(f: GroupFilters): number {
  return [f.kind !== null, f.year !== null, f.status !== null, f.personal].filter(Boolean).length;
}

export function hasFilters(f: GroupFilters): boolean {
  return f.q.trim() !== "" || activeFilterCount(f) > 0;
}

export function nameMatches(name: string, q: string): boolean {
  const words = foldText(q).split(/\s+/).filter(Boolean);
  const folded = foldText(name);
  return words.every((w) => folded.includes(w));
}

/** Every filter must hold (AND). The main group is never filtered out. */
export function applyGroupFilters<T extends ListRow>(rows: T[], f: GroupFilters): T[] {
  return rows.filter(
    (g) =>
      g.is_main ||
      (nameMatches(g.name, f.q) &&
        (f.kind === null || g.kind === f.kind) &&
        (f.year === null || (g.years ?? []).includes(f.year)) &&
        (f.status === null || (f.status === "settled") === (g.settled ?? false)) &&
        (!f.personal || g.has_my_personal === true)),
  );
}

/** Years any row has expenses in, newest first (the Year filter's options). */
export function yearOptions(rows: ListRow[]): number[] {
  return [...new Set(rows.flatMap((g) => g.years ?? []))].sort((a, b) => b - a);
}

/** Compare trips (082) is offered from two trips on. */
export const canCompareTrips = (rows: ListRow[]): boolean => rows.filter((g) => g.kind === "trip").length > 1;

const byName = (a: ListRow, b: ListRow) => a.name.localeCompare(b.name, undefined, { sensitivity: "base" }) || a.id - b.id;

export function sortRows<T extends ListRow>(rows: T[], sort: Sort): T[] {
  const out = [...rows];
  if (sort === "name") return out.sort(byName);
  // Last activity, newest first; a group without any goes last.
  return out.sort((a, b) => {
    const x = a.last_activity ?? "";
    const y = b.last_activity ?? "";
    if (x !== y) return x < y ? 1 : -1;
    return byName(a, b);
  });
}

export interface Organised<T> {
  main: T[];
  active: T[];
  settled: T[];
  hidden: T[];
}

/** Rows by the server's section, each section sorted; a row without one (an older payload in a
 *  test) counts as active, or main when it is the main group. */
export function organise<T extends ListRow>(rows: T[], f: GroupFilters, sort: Sort): Organised<T> {
  const out: Organised<T> = { main: [], active: [], settled: [], hidden: [] };
  for (const g of applyGroupFilters(rows, f)) {
    const section = g.is_main ? "main" : (g.section ?? "active");
    out[section === "main" ? "main" : section].push(g);
  }
  return { main: out.main, active: sortRows(out.active, sort), settled: sortRows(out.settled, sort), hidden: sortRows(out.hidden, sort) };
}

export const SIDEBAR_YEARS_ABOVE = 10;

/** Settled rows bucketed by the year of their last activity, newest year first, "No activity"
 *  last — only when there are more than 10; otherwise one bucket with no year. */
export function settledByYear<T extends ListRow>(rows: T[]): { year: string | null; rows: T[] }[] {
  if (rows.length <= SIDEBAR_YEARS_ABOVE) return [{ year: null, rows }];
  const buckets = new Map<string, T[]>();
  for (const g of rows) {
    const key = g.last_activity ? g.last_activity.slice(0, 4) : "No activity";
    buckets.set(key, [...(buckets.get(key) ?? []), g]);
  }
  return [...buckets.entries()]
    .sort(([a], [b]) => (a === "No activity" ? 1 : b === "No activity" ? -1 : b.localeCompare(a)))
    .map(([year, list]) => ({ year, rows: list }));
}

/** The type tag a row shows next to its name; the main group shows "Main · Home" instead. */
export function kindTag(g: ListRow): string | null {
  if (g.is_main) return null;
  return KIND_LABEL[g.kind];
}

// ---- per-device memory (044: storage can throw; the list still works without it) ----

export const SORT_KEY = "sharelo.groups.sort";
export const openKey = (scope: "groups" | "sidebar", section: string) => `sharelo.${scope}.open.${section}`;

export function readStored(key: string): string | null {
  try {
    return kept.getItem(key);
  } catch {
    return null;
  }
}

export function writeStored(key: string, value: string): void {
  try {
    kept.setItem(key, value);
  } catch {
    // Not remembered on this device.
  }
}

export function readSort(): Sort {
  return readStored(SORT_KEY) === "name" ? "name" : "activity";
}
