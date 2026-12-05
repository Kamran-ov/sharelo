// Request building and initial selections for the Splitwise CSV page (035). Every number the
// page shows comes from the server; nothing here decides money.
import type { SplitwiseCsvPreview } from "../api";

export type Person = SplitwiseCsvPreview["file"]["people"][number];
/** A member id, "new" (add as a placeholder person) or "ignore" (only for all-zero people). */
export type Choice = number | "new" | "ignore";
export type Matches = Record<string, Choice | undefined>;

/** Exact name matches are pre-selected; nobody else is. */
export function initialMatches(people: Person[]): Matches {
  const out: Matches = {};
  for (const p of people) {
    if (p.suggested_member_id !== null) out[p.name] = p.suggested_member_id;
    else if (!p.has_amounts) out[p.name] = "ignore";
  }
  return out;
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

export function csvForm(file: File, opts: { people?: Record<string, Choice>; dateOrder?: "dmy" | "mdy"; acceptDeleted?: boolean }): FormData {
  const form = new FormData();
  form.append("file", file);
  if (opts.people) form.append("people", JSON.stringify(opts.people));
  if (opts.dateOrder) form.append("date_order", opts.dateOrder);
  if (opts.acceptDeleted) form.append("accept_deleted", "true");
  return form;
}

export function choiceFromSelect(value: string): Choice | undefined {
  if (value === "") return undefined;
  if (value === "new" || value === "ignore") return value;
  return Number(value);
}

export function importLine(r: { created_expenses: number; created_payments: number; skipped: number }): string {
  const e = r.created_expenses === 1 ? "1 expense" : `${r.created_expenses} expenses`;
  const p = r.created_payments === 1 ? "1 payment" : `${r.created_payments} payments`;
  return `Imported ${e} and ${p}; ${r.skipped} skipped`;
}
