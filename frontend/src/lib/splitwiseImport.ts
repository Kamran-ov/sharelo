// Request building and initial selections for the Splitwise CSV page (035). Every number the
// page shows comes from the server; nothing here decides money.
import type { SplitwiseCsvPreview } from "../api";
import type { ManualRate } from "./rates";

export type Person = SplitwiseCsvPreview["file"]["people"][number];
/** A member id, an existing account (050), "new" (add as a placeholder person) or "ignore"
 * (only for all-zero people). */
export type Choice = number | { profile: number } | "new" | "ignore";
export type Matches = Record<string, Choice | undefined>;

/** The server's suggestion: an earlier import's match (050), else an exact name match. */
function suggestion(p: Person): Choice | undefined {
  if (p.suggested_member_id !== null) return p.suggested_member_id;
  if (p.suggested_profile_id !== null) return { profile: p.suggested_profile_id };
  if (p.suggested_new) return "new";
  return undefined;
}

/** Suggestions are pre-selected; nobody else is, except all-zero people, who are left out. */
export function initialMatches(people: Person[]): Matches {
  const out: Matches = {};
  for (const p of people) {
    const s = suggestion(p);
    if (s !== undefined) out[p.name] = s;
    else if (!p.has_amounts) out[p.name] = "ignore";
  }
  return out;
}

/** True while a person's choice is still the one remembered from an earlier import: the page
 * marks it, so a remembered account never looks like a plain default (050). */
export function isRememberedMatch(p: Person, choice: Choice | undefined): boolean {
  if (!p.remembered || choice === undefined) return false;
  return matchValue(choice) === matchValue(suggestion(p));
}

/** `<select>` value: member ids as digits, accounts as `p:<profile id>`. */
export function matchValue(c: Choice | undefined): string {
  if (c === undefined) return "";
  return typeof c === "object" ? `p:${c.profile}` : String(c);
}

export function canGoToPreview(people: Person[], matches: Matches): boolean {
  return people.every((p) => {
    const c = matches[p.name];
    if (c === undefined) return false;
    return !(p.has_amounts && c === "ignore");
  });
}

export function peoplePayload(people: Person[], matches: Matches): Record<string, Choice> {
  const out: Record<string, Choice> = {};
  for (const p of people) out[p.name] = matches[p.name] ?? "ignore";
  return out;
}

/** Rows someone paid for themselves (045): CSV line -> Splitwise name or "skip". */
export type PersonalRow = SplitwiseCsvPreview["personal_rows"][number];
export type PersonalChoices = Record<string, string>;
export type MarkerField = { text: string; at: "start" | "end" };
export type Markers = Record<string, MarkerField>;

/** Off, or no marker typed: nothing is sent and the server matches nothing. */
export function markersPayload(enabled: boolean, markers: Markers): Markers | undefined {
  if (!enabled) return undefined;
  const out: Markers = {};
  for (const [name, m] of Object.entries(markers)) if (m.text.trim() !== "") out[name] = { text: m.text, at: m.at };
  return Object.keys(out).length ? out : undefined;
}

/** "Assign all to <name>" / "Skip these rows": every row the server did not match by marker. */
export function chooseAll(rows: PersonalRow[], value: string, current: PersonalChoices): PersonalChoices {
  const out = { ...current };
  for (const r of rows) if (r.how !== "marker") out[String(r.line)] = value;
  return out;
}

/** What the row's select shows: the server's decision (hand choice, marker, skip) or nothing. */
export function personalValue(row: PersonalRow): string {
  if (row.skipped) return "skip";
  return row.assigned_to ?? "";
}

/** Matched people a personal row can be given to (not the left-out ones), in file order. */
export function choosablePeople(people: Person[], matches: Matches): string[] {
  return people.filter((p) => matches[p.name] !== undefined && matches[p.name] !== "ignore").map((p) => p.name);
}

export function csvForm(
  file: File,
  opts: {
    people?: Record<string, Choice>;
    dateOrder?: "dmy" | "mdy";
    acceptDeleted?: boolean;
    acceptOtherRoute?: boolean;
    personal?: PersonalChoices;
    markers?: Markers;
    manualRates?: ManualRate[];
  },
): FormData {
  const form = new FormData();
  form.append("file", file);
  if (opts.people) form.append("people", JSON.stringify(opts.people));
  if (opts.personal && Object.keys(opts.personal).length) form.append("personal", JSON.stringify(opts.personal));
  if (opts.markers) form.append("markers", JSON.stringify(opts.markers));
  if (opts.dateOrder) form.append("date_order", opts.dateOrder);
  if (opts.acceptDeleted) form.append("accept_deleted", "true");
  if (opts.acceptOtherRoute) form.append("accept_other_route", "true");
  if (opts.manualRates && opts.manualRates.length) form.append("manual_rates", JSON.stringify(opts.manualRates));
  return form;
}

export function choiceFromSelect(value: string): Choice | undefined {
  if (value === "") return undefined;
  if (value === "new" || value === "ignore") return value;
  if (value.startsWith("p:")) return { profile: Number(value.slice(2)) };
  return Number(value);
}

export function importLine(r: { created_expenses: number; created_payments: number; skipped: number; created_personal?: number }): string {
  const e = r.created_expenses === 1 ? "1 expense" : `${r.created_expenses} expenses`;
  const p = r.created_payments === 1 ? "1 payment" : `${r.created_payments} payments`;
  const n = r.created_personal ?? 0;
  if (n === 0) return `Imported ${e} and ${p}; ${r.skipped} skipped`;
  const own = n === 1 ? "1 personal expense" : `${n} personal expenses`;
  return `Imported ${e}, ${p} and ${own}; ${r.skipped} skipped`;
}
