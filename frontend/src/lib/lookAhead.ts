// Ticket 080: every sentence of the Look ahead card and of Next 30 days, for both layouts. No
// arithmetic: spent, known, estimate, expected end and range come from the server as they are.
import type { GroupDetail, Schemas } from "../api";
import { monthKeyName, shortDate } from "./insights";
import { formatMoney } from "./money";
import { dayText } from "./subscriptions";

export type LookAhead = Schemas["LookAhead"];
export type PlannedPayment = LookAhead["known"]["rows"][number];
export type Upcoming = Schemas["UpcomingPayments"];

/** Rows shown before "Show all". */
export const FIRST_ROWS = 5;

/** "1,815.66 – 1,841.86"; one number when the range has no width; "at least …" without an estimate. */
export function expectedText(d: Pick<LookAhead, "expected" | "known_end_cents">): string {
  const e = d.expected;
  if (!e) return `at least ${formatMoney(d.known_end_cents)}`;
  if (e.low_cents === e.high_cents) return formatMoney(e.cents);
  return `${formatMoney(e.low_cents)} – ${formatMoney(e.high_cents)}`;
}

/** "Estimated from September to November"; with the years when they differ. */
export function basisText(months: string[]): string {
  const names = months.map(monthKeyName);
  const oneYear = new Set(months.map((m) => m.slice(0, 4))).size === 1;
  const shown = oneYear ? names.map((n) => n.split(" ")[0]) : names;
  return shown.length === 2 ? `Estimated from ${shown[0]} and ${shown[1]}` : `Estimated from ${shown[0]} to ${shown[shown.length - 1]}`;
}

/** "Without Sofa 900.00 (14 Nov)": purchases the estimate does not count. Null when there are none. */
export function leftOutText(rows: NonNullable<LookAhead["estimate"]>["left_out"]): string | null {
  if (rows.length === 0) return null;
  return `Without one-off purchases: ${rows.map((r) => `${r.label} ${formatMoney(r.cents)} (${shortDate(r.date)})`).join(", ")}`;
}

export function whenText(p: Pick<PlannedPayment, "date" | "state">, today: string): string {
  if (p.state === "in_review") return `${dayText(p.date, today)} · waiting in your bank review`;
  if (p.state === "late") return `expected ${dayText(p.date, today)}, not recorded yet`;
  return p.date === today ? "today" : dayText(p.date, today);
}

/** One line per group whose recurring payments nobody has answered yet: they are in no part. */
export function unansweredLines(rows: LookAhead["unanswered"]): { groupId: number; text: string }[] {
  const byGroup = new Map<number, string[]>();
  for (const r of rows) byGroup.set(r.group_id, [...(byGroup.get(r.group_id) ?? []), r.label]);
  return [...byGroup].map(([groupId, labels]) => ({
    groupId,
    text: `${labels.length === 1 ? "1 payment looks" : `${labels.length} payments look`} recurring but ${labels.length === 1 ? "is" : "are"} not tracked, so not counted here: ${labels.join(", ")}`,
  }));
}

/** Whether the card says anything. A short trip has no usual month, so it stays without one. */
export function hasLookAhead(d: LookAhead, group: Pick<GroupDetail, "kind"> | null): boolean {
  return group?.kind !== "trip" || d.estimate !== null || d.known.rows.length > 0;
}
