// Ticket 063: whose figure Insights shows, and which one. Words used everywhere: Spent = the
// person's own share, Paid = the money that left their pocket, Shared / Personal = the two parts
// of Spent. Every amount comes from the API in cents; this file reads the URL, names people and
// builds the links whose list total equals the number clicked.
import type { GroupDetail } from "../api";
import { toSearch, type Filters } from "./expenseFilters";
import type { InsightScope, TripsMode } from "./insights";
import { formatMoney } from "./money";

export type Measure = "spent" | "paid";
export type Kind = "all" | "personal" | "shared";
/** `id` is a member id in a group's own Insights and a profile id in Home. */
export type Person = { id: number; label: string; slot: number };
export type Lens = { person: Person | null; measure: Measure };

export const EVERYONE: Lens = { person: null, measure: "spent" };
export const lensActive = (l: Lens) => l.person !== null || l.measure === "paid";

/** The people of a scope in member order, never by rank. Home: the main group's profiles. */
export function peopleOf(group: Pick<GroupDetail, "members"> | undefined, scope: InsightScope): Person[] {
  const members = group?.members ?? [];
  if (scope === "group") return members.map((m) => ({ id: m.id, label: m.display_name, slot: m.color_slot }));
  return members.flatMap((m) => (m.profile_id == null ? [] : [{ id: m.profile_id, label: m.display_name, slot: m.color_slot }]));
}

const FILLS = ["bg-person-1", "bg-person-2", "bg-person-3", "bg-person-4", "bg-person-5", "bg-person-6", "bg-person-7", "bg-person-8"];
/** The person's fill: by their slot, so a filter or another order never repaints anyone. */
export const personFill = (slot: number) => FILLS[(slot - 1) % FILLS.length];

// ---- the URL --------------------------------------------------------------------------------

const int = (v: string | null) => (v !== null && /^\d+$/.test(v) ? Number(v) : null);
/** The keys that say who and what; a drill-down and its Back link carry them all. */
export const LENS_KEYS = ["scope", "person", "measure"] as const;

/** Who the URL names. `unknown`: it names someone who is not counted here — shown as everyone,
 *  and said so on the page. */
export function readLens(params: URLSearchParams, people: Person[]): { lens: Lens; unknown: boolean } {
  if (people.length < 2) return { lens: EVERYONE, unknown: false }; // a personal tracker has no filter
  const raw = params.get("person");
  const person = people.find((p) => p.id === int(raw)) ?? null;
  return { lens: { person, measure: params.get("measure") === "paid" ? "paid" : "spent" }, unknown: raw !== null && person === null };
}

export const readKind = (params: URLSearchParams): Kind => {
  const kind = params.get("kind");
  return kind === "personal" || kind === "shared" ? kind : "all";
};

/** The API parameters of a lens; none for everyone's Spent, so those requests are unchanged. */
export function lensParams(l: Lens): Record<string, string> {
  return { ...(l.person ? { person: String(l.person.id) } : {}), ...(l.measure === "paid" ? { measure: "paid" } : {}) };
}

/** The lens (and scope) as a query to append to a drill-down link. */
export function lensQuery(l: Lens): string {
  const q = new URLSearchParams(lensParams(l)).toString();
  return q ? `&${q}` : "";
}

/** Scope This group ↔ Home: ids mean members in one and profiles in the other, so the person is
 *  carried over by profile, or dropped (null) when they are not counted there. */
export function mapPerson(id: number | null, to: InsightScope, group: Pick<GroupDetail, "members">, homePeople: Person[]): number | null {
  if (id === null) return null;
  if (to === "home") {
    const profile = group.members.find((m) => m.id === id)?.profile_id ?? null;
    return homePeople.some((p) => p.id === profile) ? profile : null;
  }
  return group.members.find((m) => m.profile_id === id)?.id ?? null;
}

// ---- words ----------------------------------------------------------------------------------

/** "Ann's share", "paid by Ann", "paid by us"; null for everyone's Spent (the page's own word). */
export function lensWord(l: Lens): string | null {
  if (l.person) return l.measure === "paid" ? `paid by ${l.person.label}` : `${l.person.label}’s share`;
  return l.measure === "paid" ? "paid" : null;
}

/** "Ann 120.00 more than Bea" / "The same for both"; `diff` is a − b. Never a judgement word. */
export function differenceText(a: string, b: string, diff: number): string {
  if (diff === 0) return "The same for both";
  return diff > 0 ? `${a} ${formatMoney(diff)} more than ${b}` : `${b} ${formatMoney(-diff)} more than ${a}`;
}

export const KIND_LABELS: Record<Kind, string> = { all: "All spending", personal: "Personal only", shared: "Shared only" };

export function budgetsHiddenText(l: Lens): string {
  return l.person ? "Budgets are set for the whole group, so they are hidden while you look at one person." : "Budgets count what was spent, so they are hidden while you look at Paid.";
}

// ---- the list behind a number ----------------------------------------------------------------

export type ListTarget = {
  scope: InsightScope;
  groupId: number;
  mainGroupId: number;
  range: { from: string; to: string };
  category?: string | number;
  kind?: Kind;
  /** Home with trips as one line: the number is one group's rows (the main group, or the trip). */
  group?: number;
  extra?: Partial<Filters>;
};

/** The filters whose list total equals a person's (or, for Paid, the household's) number. */
export function lensFilters(l: Lens, t: ListTarget): Filters {
  const f: Filters = { from: t.range.from, to: t.range.to, ...t.extra };
  if (t.category !== undefined) f.category = Number(t.category);
  if (t.kind && t.kind !== "all") f.kind = t.kind;
  if (l.person) f[l.measure === "paid" ? "payer" : "shareOf"] = l.person.id;
  if (t.scope === "home") {
    f.home = true;
    if (t.group !== undefined) f.group = t.group;
    if (!l.person && l.measure === "paid") f.ourPaid = true;
  }
  return f;
}

export const lensListLink = (l: Lens, t: ListTarget) => `/g/${t.scope === "home" ? t.mainGroupId : t.groupId}/expenses?${toSearch(lensFilters(l, t)).toString()}`;

/** In Home with trips as one line a category is the main group's part only. */
export const lineGroup = (scope: InsightScope, trips: TripsMode, mainGroupId: number) => (scope === "home" && trips === "lines" ? mainGroupId : undefined);
