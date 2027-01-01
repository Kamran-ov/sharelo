// Ticket 081: every sentence of the trip card, for both layouts. No arithmetic about money: the
// server answers with one row per date and the card prints the row of the phone's own date.
import type { GroupDetail, Schemas } from "../api";
import { shortDay } from "./dates";
import { formatMoney, parseAmountForSubmit } from "./money";
import { kept } from "./demo";

export type Trip = Schemas["Trip"];
export type TripView = Trip["views"][number];
export type TripDay = TripView["days"][number];
export type AdvanceRow = TripView["advance"]["rows"][number];

export const tripPath = (groupId: number) => `/groups/${groupId}/trip/`;

/** The row of the date where the phone is, never of the server's. */
export const dayOf = (view: TripView, today: string): TripDay | undefined => view.days.find((d) => d.date === today);

/** The one answer to "is this trip over?" (082, ADR 037), for the card, the summary and the table: by the phone's own date. */
export const isFinished = (finishedFrom: string | null, today: string): boolean => finishedFrom !== null && finishedFrom <= today;

// Per device, as the main-group question (051). The date is remembered, not only the group: with another last day, or a new
// expense in a trip without one, the card comes back.
const dismissKey = (profileId: number | null, groupId: number) => `sharelo.tripFinished.${profileId ?? "guest"}.${groupId}`;

export function finishedDismissed(profileId: number | null, groupId: number, finishedFrom: string): boolean {
  try {
    return kept.getItem(dismissKey(profileId, groupId)) === finishedFrom;
  } catch {
    return false;
  }
}

export function dismissFinished(profileId: number | null, groupId: number, finishedFrom: string): void {
  try {
    kept.setItem(dismissKey(profileId, groupId), finishedFrom);
  } catch {
    // not remembered on this device; the card shows again next time
  }
}

export const NO_ROW = "No figures for this date. They need internet.";

/** Which figures are shown first: mine when I have a budget of my own, else everyone's. */
export function firstView(trip: Trip): TripView | undefined {
  return trip.views.find((v) => v.mine && v.budget) ?? trip.views[0];
}

export const viewLabel = (v: TripView): string => (v.person_id === null ? "Everyone" : v.mine ? "Me" : (v.person_name ?? "?"));

export interface Headline {
  text: string;
  over: boolean;
}

export function headline(d: TripDay, currency: string): Headline {
  const money = (cents: number) => `${formatMoney(cents)} ${currency}`;
  if (d.state === "over_budget") return { text: `Over budget by ${money(d.over_cents ?? 0)}`, over: true };
  if (d.phase === "before") return { text: d.days_to_go === 1 ? "1 day to go" : `${d.days_to_go} days to go`, over: false };
  if (d.state === "over_today") return { text: `${money(d.over_cents ?? 0)} over for today`, over: true };
  if (d.can_spend_cents !== null) return { text: `You can still spend ${money(d.can_spend_cents)} today`, over: false };
  if (d.phase !== "none" && d.average_cents !== null) return { text: `${money(d.average_cents)} a day so far`, over: false };
  if (d.phase !== "none") return { text: `${money(d.today_cents)} spent today`, over: false };
  return { text: `${money(d.total_cents)} spent`, over: false };
}

/** The lines under the headline, in the order they are read. */
export function subLines(d: TripDay): string[] {
  const out: string[] = [];
  if (d.local) out.push(`≈ ${formatMoney(d.local.cents)} ${d.local.currency}`);
  if (d.coming_days_cents !== null && d.phase === "before") out.push(`${formatMoney(d.coming_days_cents)} a day during the trip`);
  if (d.coming_days_cents !== null && d.state === "over_today") out.push(`${formatMoney(d.coming_days_cents)} a day from tomorrow`);
  if (d.plan_diff_cents !== null && d.state !== "over_budget") out.push(planText(d.plan_diff_cents));
  return out;
}

export function planText(diff: number): string {
  if (diff === 0) return "On plan";
  return `${formatMoney(Math.abs(diff))} ${diff > 0 ? "under" : "over"} the plan`;
}

export interface Fact {
  key: string;
  label: string;
  value: string;
  note?: string;
}

/** The figures below. "Paid in advance" is not here: it opens its list. */
export function facts(v: TripView, d: TripDay): Fact[] {
  const out: Fact[] = [];
  if (d.phase !== "none") {
    const daily = d.before_cents + d.today_cents;
    const note = d.phase !== "before" && d.today_cents > 0 ? `${formatMoney(d.today_cents)} of it today` : undefined;
    if (d.phase !== "before" || daily > 0) out.push({ key: "daily", label: "Daily spending so far", value: formatMoney(daily), note });
    if (d.later_cents > 0) out.push({ key: "later", label: "Dated later", value: formatMoney(d.later_cents) });
  }
  out.push({ key: "total", label: d.phase === "before" ? "Already paid" : "Total", value: formatMoney(d.total_cents) });
  // Without a budget the average is the headline already.
  if (d.average_cents !== null && d.state !== null) out.push({ key: "average", label: "Average per day so far", value: formatMoney(d.average_cents) });
  if (d.days_left !== null) out.push({ key: "days", label: "Days left, with today", value: String(d.days_left) });
  if (v.budget) out.push({ key: "budget", label: "Budget", value: formatMoney(v.budget.amount_cents) });
  return out;
}

const REASON: Record<AdvanceRow["reason"], string> = {
  before_start: "before the trip",
  category: "flight or accommodation",
  by_hand: "chosen by hand",
};
export const advanceMeta = (r: AdvanceRow): string => `${shortDay(r.date)} · ${REASON[r.reason]}`;

/** What the settings say about the dates. */
export function datesText(trip: Pick<Trip, "start_date" | "end_date">): string {
  if (!trip.start_date) return "No dates set";
  const day = (d: string) => `${shortDay(d)} ${d.slice(0, 4)}`;
  return trip.end_date ? `${day(trip.start_date)} to ${day(trip.end_date)}` : `From ${day(trip.start_date)}`;
}

// ---- the form ----

export interface TripDraft {
  start: string;
  end: string;
  /** Whole group's and my own budget as typed; empty = none. */
  group: string;
  mine: string;
  visible: boolean;
}

const budgetOf = (trip: Trip, mine: boolean) => trip.views.find((v) => (mine ? v.mine : v.person_id === null))?.budget ?? null;

export function draftOf(trip: Trip, toInput: (cents: number) => string): TripDraft {
  const group = budgetOf(trip, false);
  const mine = budgetOf(trip, true);
  return {
    start: trip.start_date ?? "",
    end: trip.end_date ?? "",
    group: group ? toInput(group.amount_cents) : "",
    mine: mine ? toInput(mine.amount_cents) : "",
    visible: mine?.visible_to_others ?? false,
  };
}

export interface Request {
  method: "PATCH" | "POST" | "DELETE";
  path: string;
  body?: Record<string, unknown>;
}

export const AMOUNT_HINT = "Enter an amount like 800 or 800.50, or leave it empty.";
export const ERRORS: Record<string, string> = {
  trip_needs_start: "Set a start date too.",
  invalid_range: "The trip ends before it starts.",
  invalid_amount: AMOUNT_HINT,
  budget_exists: "Somebody has just set this budget. Close the form and look again.",
  not_a_trip: "This group is not a trip any more.",
};
// What the server takes: `sharelo/params.py`. Said here, its refusal could not name the field.
const MAX_CENTS = 2 ** 31 - 1;
export const AMOUNT_TOO_HIGH = `The highest amount is ${formatMoney(MAX_CENTS)}.`;
export const YEAR_HINT = "Enter a year between 1900 and 2999.";

export type TripField = "start" | "end" | "group" | "mine";
/** The message under each field (091). */
export type FieldErrors = Partial<Record<TripField, string>>;

/** A draft that can be saved: dates or null, whole cents or null. */
export interface TripValues {
  start: string | null;
  end: string | null;
  group: number | null;
  mine: number | null;
  visible: boolean;
}

const yearFits = (date: string) => Number(date.split("-")[0]) >= 1900 && Number(date.split("-")[0]) <= 2999;

/** What the form offers besides the dates and my own budget: a budget for everyone, and showing mine to others. */
export interface Offer {
  everyone: boolean;
  sharing: boolean;
}

/** The one check of the form, for the settings and for creating a group. `values` is null while there is an error.
 *  What was typed in a field that is not offered any more is left out. */
export function checkDraft(draft: TripDraft, offer: Offer): { errors: FieldErrors; values: TripValues | null } {
  const errors: FieldErrors = {};
  if (draft.start && !yearFits(draft.start)) errors.start = YEAR_HINT;
  if (draft.end && !yearFits(draft.end)) errors.end = YEAR_HINT;
  else if (draft.end && !draft.start) errors.start = ERRORS.trip_needs_start;
  else if (draft.end && !errors.start && draft.end < draft.start) errors.end = ERRORS.invalid_range;
  const amount = (field: "group" | "mine"): number | null => {
    const text = draft[field].trim();
    if (text === "") return null;
    const cents = parseAmountForSubmit(text);
    if (cents === null || cents <= 0) errors[field] = AMOUNT_HINT;
    else if (cents > MAX_CENTS) errors[field] = AMOUNT_TOO_HIGH;
    return cents;
  };
  const values = { start: draft.start || null, end: draft.end || null, group: offer.everyone ? amount("group") : null, mine: amount("mine"), visible: offer.sharing && draft.visible };
  return { errors, values: Object.keys(errors).length > 0 ? null : values };
}

/** The field a refusal of the server is about; null: it has none and stands at the bottom of the form. */
export function fieldOf(code: string, data?: Record<string, unknown>): TripField | "kind" | null {
  if (code === "trip_needs_start") return "start";
  if (code === "invalid_range") return "end";
  if (code === "invalid_kind") return "kind";
  // The refusals of a budget say which one.
  return data?.person === "me" ? "mine" : data?.person === "group" ? "group" : null;
}

/** In the settings. Somebody alone in the group has what they set on creating it (091), to change or remove; no more, the server refuses it. */
export function offerOf(group: Pick<GroupDetail, "is_solo">, trip: Trip): Offer {
  const everyone = !group.is_solo || budgetOf(trip, false) !== null;
  return { everyone, sharing: everyone || budgetOf(trip, true)?.visible_to_others === true };
}

/** What has to be sent, against what is stored now. */
export function changes(trip: Trip, v: TripValues, groupId: number): Request[] {
  const base = tripPath(groupId);
  const out: Request[] = [];
  if (v.start !== trip.start_date || v.end !== trip.end_date) out.push({ method: "PATCH", path: base, body: { start_date: v.start, end_date: v.end } });
  for (const mine of [false, true]) {
    const stored = budgetOf(trip, mine);
    const cents = mine ? v.mine : v.group;
    if (cents === null) {
      if (stored) out.push({ method: "DELETE", path: `${base}budgets/${stored.id}/` });
      continue;
    }
    const shown = mine ? { visible_to_others: v.visible } : {};
    if (!stored) out.push({ method: "POST", path: `${base}budgets/`, body: { amount_cents: cents, person: mine ? "me" : "group", ...shown } });
    else if (stored.amount_cents !== cents || (mine && stored.visible_to_others !== v.visible))
      out.push({ method: "PATCH", path: `${base}budgets/${stored.id}/`, body: { amount_cents: cents, ...shown } });
  }
  return out;
}

export const EMPTY_DRAFT: TripDraft = { start: "", end: "", group: "", mine: "", visible: false };

/** `trip` in the request that creates the group; undefined when nothing was filled in. */
export function createTrip(v: TripValues): Schemas["TripCreate"] | undefined {
  const budgets: Schemas["TripBudgetWrite"][] = [];
  if (v.group !== null) budgets.push({ amount_cents: v.group, person: "group" });
  if (v.mine !== null) budgets.push({ amount_cents: v.mine, person: "me", visible_to_others: v.visible });
  const out = { ...(v.start ? { start_date: v.start } : {}), ...(v.end ? { end_date: v.end } : {}), ...(budgets.length > 0 ? { budgets } : {}) };
  return Object.keys(out).length > 0 ? out : undefined;
}

/** Whether an expense of this group can be counted per day or in advance. */
export const hasPerDay = (group: Pick<GroupDetail, "kind" | "trip_start">): boolean => group.kind === "trip" && !!group.trip_start;
