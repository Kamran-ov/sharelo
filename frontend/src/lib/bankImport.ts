/**
 * Review list helpers. No split rule lives here: the suggestion and the per-category Shared split
 * both come from the server; this file only picks between them and formats.
 */

import { formatCents } from "./money";

export type Params = Record<string, unknown>;
export type Decision = "shared" | "personal" | "skip";

/** The row buttons: a solo group (036) has Add (sent as `personal`) and Skip, no Shared. */
export function decisionButtons(solo: boolean): { decision: Decision; label: string }[] {
  if (solo)
    return [
      { decision: "personal", label: "Add" },
      { decision: "skip", label: "Skip" },
    ];
  return [
    { decision: "shared", label: "Shared" },
    { decision: "personal", label: "Personal" },
    { decision: "skip", label: "Skip" },
  ];
}

export interface Triple {
  category: number;
  preset: string;
  params: Params;
}

interface SuggestionLike {
  category: number;
  preset: string;
  params: Params;
}

/**
 * What a row shows and sends. The suggested category keeps the suggestion's own split (a rule's or
 * the last choice's); any other category takes `categorySplits[category]` from the same response.
 * Mirrors `resolve_row` step 3 on the server. `null` when the server sent no split for it.
 */
export function rowChoice(
  suggestion: SuggestionLike,
  categorySplits: Record<string, { preset: string; params: Params }>,
  chosen?: number,
  solo = false,
): Triple | null {
  // A solo group (036) only adds personal expenses, so any category works and no split is shown.
  if (solo) return { category: chosen ?? suggestion.category, preset: "personal", params: {} };
  if (chosen === undefined || chosen === suggestion.category) {
    return { category: suggestion.category, preset: suggestion.preset, params: suggestion.params };
  }
  const split = categorySplits[String(chosen)];
  return split ? { category: chosen, preset: split.preset, params: split.params } : null;
}

/** Human label for a Shared split, seen from `me` (the payer). */
export function splitLabel(preset: string, params: Params, me: number, memberIds: number[]): string {
  const two = memberIds.length === 2;
  switch (preset) {
    case "equal":
      return two ? "50/50" : `Equal (${memberIds.length})`;
    case "personal":
      return "Only me";
    case "full_for_other":
      return "All the other";
    case "percentage": {
      const bp = (params.basis_points ?? {}) as Record<string, number>;
      const mine = bp[String(me)];
      if (two && typeof mine === "number" && mine % 100 === 0) return `${mine / 100}/${100 - mine / 100}`;
      return "Custom %";
    }
    default:
      return "Custom";
  }
}

export function resolveBody(decision: Decision, triple: Triple, remember: boolean, description?: string): Record<string, unknown> {
  if (decision === "skip") return { decision };
  const text = description === undefined ? {} : { description };
  if (decision === "personal") return { decision, category: triple.category, remember, ...text };
  return { decision, category: triple.category, preset: triple.preset, params: triple.params, remember, ...text };
}

/** One line once a row is decided; the description leads when there is one. */
export function resultLine(decision: Decision, categoryName: string, label: string, description?: string, solo = false): string {
  if (decision === "skip") return "Skipped";
  if (solo) return [description ? `Added · ${description}` : "Added", categoryName].join(" · ");
  const head = description ? `${decision === "personal" ? "Personal" : "Shared"} · ${description}` : decision === "personal" ? "Personal" : "Shared";
  if (decision === "personal") return `${head} · ${categoryName}`;
  return `${head} · ${categoryName} · ${label}`;
}

/** Where a suggestion came from, as the small hint under a row; null when there is nothing to say. */
export function historyHint(suggestion: { basis: string; times_used: number }): string | null {
  if (suggestion.basis === "history") return `from history · used ${suggestion.times_used}×`;
  if (suggestion.basis === "rule") return "from shop rule";
  return null;
}

// ---- 040: chips, "added by hand?", bulk accept ----

export type ReviewState = "to_review" | "suggested" | "possibly_added" | "done" | "skipped";

export const REVIEW_CHIPS: { state: ReviewState; label: string }[] = [
  { state: "to_review", label: "To review" },
  { state: "suggested", label: "Suggested" },
  { state: "possibly_added", label: "Possibly added" },
  { state: "done", label: "Done" },
  { state: "skipped", label: "Skipped" },
];

/** `?state=` → a known chip; anything else is the default list. */
export function reviewState(raw: string | null): ReviewState {
  return REVIEW_CHIPS.some((c) => c.state === raw) ? (raw as ReviewState) : "to_review";
}

export interface CurrencyTotal {
  currency: string;
  cents: number;
}

/** "812.40" for the group currency, "11.00 USD" for any other, group currency first. Totals come from the server. */
export function totalsText(totals: CurrencyTotal[], groupCurrency: string): string {
  const ordered = [...totals].sort((a, b) => Number(b.currency === groupCurrency) - Number(a.currency === groupCurrency));
  return ordered.map((t) => (t.currency === groupCurrency ? formatCents(t.cents) : `${formatCents(t.cents)} ${t.currency}`)).join(" + ");
}

export function bulkLabel(count: number, totals: CurrencyTotal[], groupCurrency: string): string {
  return `Accept ${count} from your rules (${totalsText(totals, groupCurrency)})`;
}

export function bulkConfirmText(count: number, totals: CurrencyTotal[], groupCurrency: string): string {
  const noun = count === 1 ? "expense" : "expenses";
  return `Add ${count} ${noun}, ${totalsText(totals, groupCurrency)} in total, each with its suggested category and split.`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2026-11-12" → "12 Nov", read from the text: no Date, so no timezone can move the day. */
export function dayMonth(date: string): string {
  const [, m, d] = date.split("-");
  return `${Number(d)} ${MONTHS[Number(m) - 1] ?? m}`;
}

export function flagLine(recorded: { description: string; date: string }): string {
  return `Looks like ${recorded.description} · ${dayMonth(recorded.date)} you added by hand`;
}

// ---- 041: start date, re-uploads, "imported before?" ----

/** The line under the file input after an upload; the before-start part only when rows were left out. */
export function uploadLine(created: number, skipped: number, ignored: number, beforeStart: number): string {
  const head = `${created} new, ${skipped} already imported, ${ignored} not money out`;
  return beforeStart > 0 ? `${head}, ${beforeStart} before the start date` : head;
}

/** The server message without its `code: ` prefix ("This file was already uploaded on 3 Nov"). */
export function serverMessage(code: string, detail: string): string {
  return detail.startsWith(`${code}: `) ? detail.slice(code.length + 2) : detail;
}

export function reimportLine(earlier: { description: string; date: string; uploaded_on: string }): string {
  return `Maybe imported before: ${earlier.description} · ${dayMonth(earlier.date)} from your ${dayMonth(earlier.uploaded_on)} upload`;
}

const REFUSALS: Record<string, string> = {
  not_pending: "already decided",
  row_already_resolved: "already decided elsewhere",
  possibly_recorded: "may already be added by hand",
  possibly_reimported: "may repeat a row you uploaded before",
  no_confident_suggestion: "no shop rule or history",
  not_found: "not one of your rows",
  no_rate: "no exchange rate for that day",
  duplicate_external_id: "already an expense in another group",
};

/** Why bulk accept left a row alone, in words. Unknown codes are shown as they are. */
export function refusalText(code: string): string {
  return REFUSALS[code] ?? code;
}

/** The line a decided row shows in the Done and Skipped lists. */
export function decidedLine(status: string, result: { description: string; category_name: string; deleted: boolean } | null): string {
  if (status === "skipped" || !result) return "Skipped";
  const head = status === "linked" ? `Linked to ${result.description}` : `${status === "personal" ? "Personal" : "Shared"} · ${result.description} · ${result.category_name}`;
  return result.deleted ? `${head} (expense deleted since)` : head;
}
