/**
 * Review list helpers. No split rule lives here: the suggestion and the per-category Shared split
 * both come from the server; this file only picks between them and formats.
 */

import { skippedLine } from "./bankFormats";
import { formatMoney } from "./money";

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
      return two ? "50/50" : memberIds.length === 1 ? "Only me" : `Equal (${memberIds.length})`;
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
  // 064: Skip with Remember = always skip this shop.
  if (decision === "skip") return remember ? { decision, remember } : { decision };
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
  return ordered.map((t) => (t.currency === groupCurrency ? formatMoney(t.cents) : `${formatMoney(t.cents)} ${t.currency}`)).join(" + ");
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

/**
 * The summary after an upload (060): new rows go to review; skipped lines are counted per reason
 * ("2 status CANCELLED"); the before-start part only when rows were left out.
 */
export function uploadLine(res: { created: number; duplicate: number; skipped: Record<string, number>; before_start: number; joined_earlier?: number; always_skipped?: number }): string {
  const parts = [`${res.created} new to review`, `${res.duplicate} already imported`];
  const skipped = skippedLine(res.skipped);
  if (skipped) parts.push(`skipped: ${skipped}`);
  if (res.before_start > 0) parts.push(`${res.before_start} before the start date`);
  if (res.joined_earlier) parts.push(joinedText(res.joined_earlier));
  if (res.always_skipped) parts.push(`${res.always_skipped} always skipped`);
  return parts.join(", ");
}

// ---- 061: one payment paid from several balances ----

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

function joinedText(n: number): string {
  return `${plural(n, "line is another part", "lines are other parts")} of a payment imported before, added as ${n === 1 ? "its own row" : "their own rows"}`;
}

/**
 * The notice above the review list about my last upload (061 review round 1, point 4): read from
 * `last_upload`, so it is the same right after the upload and after a reload. Null when the
 * upload had nothing of this kind to say.
 */
export function lastUploadNotice(last: { skipped: Record<string, number>; joined_earlier: number; always_skipped?: number } | null | undefined): string | null {
  if (!last) return null;
  const parts: string[] = [];
  const identical = last.skipped.identical_line ?? 0;
  if (identical > 0) parts.push(`${plural(identical, "identical line", "identical lines")} skipped`);
  if (last.joined_earlier > 0) parts.push(joinedText(last.joined_earlier));
  if (last.always_skipped) parts.push(`${last.always_skipped} always skipped (see Skipped)`);
  return parts.length ? `Last upload: ${parts.join(" · ")}` : null;
}

export interface PaymentPartLike {
  id: number;
  part: number;
  amount_cents: number;
  currency: string;
}

export interface PaymentLike {
  merged: boolean;
  part: number;
  of: number;
  parts: PaymentPartLike[];
  amount_cents: number | null;
  original_amount_cents: number | null;
  original_currency: string | null;
}

/**
 * The review list's order: by date, then id — except that the parts of one payment (061) sit
 * together in part order (their ids follow the bank id, not the part number).
 */
export function reviewOrder(a: { id: number; date: string; payment?: { key: string; part: number } | null }, b: typeof a): number {
  if (a.date !== b.date) return a.date < b.date ? -1 : 1;
  const ka = a.payment?.key ?? "";
  const kb = b.payment?.key ?? "";
  if (ka !== kb) return ka < kb ? -1 : 1;
  if (ka && a.payment!.part !== b.payment!.part) return a.payment!.part - b.payment!.part;
  return a.id - b.id;
}

/** "Paid from 2 balances" on a merged row; "part 1/2" on a part shown on its own. */
export function paymentLabel(p: PaymentLike): string {
  return p.merged ? `Paid from ${p.parts.length} balances` : `part ${p.part}/${p.of}`;
}

/** One balance's part: "41,300.00 VND". */
export function partLine(part: PaymentPartLike): string {
  return `${formatMoney(part.amount_cents)} ${part.currency}`;
}

/**
 * What a row's amount reads. A merged payment shows what the shop got (its original, e.g.
 * "480,000.00 VND") and the one expense's amount in the group currency beside it; with no rate
 * held the parts are listed. Amounts come from the server: no money maths here.
 */
export function paymentAmount(row: { amount_cents: number; currency: string; payment?: PaymentLike | null }, groupCurrency: string): { main: string; converted: string | null } {
  const p = row.payment;
  if (!p || !p.merged) return { main: `${formatMoney(row.amount_cents)} ${row.currency}`, converted: null };
  const converted = p.amount_cents === null ? null : `${formatMoney(p.amount_cents)} ${groupCurrency}`;
  if (p.original_amount_cents !== null && p.original_currency) {
    return { main: `${formatMoney(p.original_amount_cents)} ${p.original_currency}`, converted };
  }
  if (converted) return { main: converted, converted: null };
  return { main: p.parts.map(partLine).join(" + "), converted: null };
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
  money_in_row: "money in: skip it or link it to an expense",
  link_target_invalid: "that expense is not one this refund can belong to",
  duplicate_external_id: "already an expense in another group",
  payment_merged: "part of a payment: decide it on its first line",
  payment_incomplete: "a part of this payment is missing",
  payment_key_held: "this payment's bank id is already an expense",
  row_edited: "you changed this row; import it as shown",
  suggested_skip: "suggested as Skip",
  no_shop_text: "no shop name to remember",
};

/** Why bulk accept left a row alone, in words. Unknown codes are shown as they are. */
export function refusalText(code: string): string {
  return REFUSALS[code] ?? code;
}

/** The line a decided row shows in the Done and Skipped lists. */
export function decidedLine(status: string, result: { description: string; category_name: string; deleted: boolean } | null, skipReason = ""): string {
  if (status === "skipped" && skipReason === "always_skip") return "Always skipped";
  if (status === "skipped" || !result) return "Skipped";
  const head = status === "linked" ? `Linked to ${result.description}` : `${status === "personal" ? "Personal" : "Shared"} · ${result.description} · ${result.category_name}`;
  return result.deleted ? `${head} (expense deleted since)` : head;
}

// ---- 053/064: one pending row's choices, saved on the server as they are made ----

/** What a pending row shows: the suggestion with the person's own changes on top. */
export interface Draft {
  include: boolean;
  category: number;
  description: string;
  decision: Decision;
  remember: boolean;
}

/** Only what differs from the suggestion; null (or absent) = as suggested. */
export interface DraftChange {
  include?: boolean | null;
  category?: number | null;
  description?: string | null;
  decision?: Decision | null;
  remember?: boolean | null;
}

export interface SavedRule {
  match_text: string;
  action: "add" | "skip";
  category: number | null;
  category_name: string | null;
  preset: string;
  params: Params;
  exact: boolean;
  same_shop: boolean;
  outranks: boolean;
}

interface DraftableRow {
  suggestion: (SuggestionLike & { decision: string; description: string; basis: string; skip_reason?: string | null }) | null;
  possibly_recorded: unknown;
  possibly_reimported: unknown;
  direction?: string;
  draft?: DraftChange | null;
  flag_key?: string;
  shop_text?: string;
  shop_key?: string;
  saved_rule?: SavedRule | null;
}

/** Either 040 "possibly added by hand" or 041 "maybe imported before". */
export function isFlagged(row: Pick<DraftableRow, "possibly_recorded" | "possibly_reimported">): boolean {
  return !!row.possibly_recorded || !!row.possibly_reimported;
}

/**
 * The starting draft: the suggestion's category, description and decision; included unless the
 * row is flagged (a flagged row needs a conscious "include", 040). A solo group (036) only adds
 * personal expenses. `null` for a row without a suggestion (a decided row).
 */
export function draftFromSuggestion(row: DraftableRow, solo = false): Draft | null {
  const s = row.suggestion;
  if (!s) return null;
  // 060: money in never becomes an expense; it starts excluded, as a Skip if included.
  if (row.direction === "in") return { include: false, category: s.category, description: s.description, decision: "skip", remember: false };
  return {
    include: !isFlagged(row),
    category: s.category,
    description: s.description,
    // 064: Skip can be suggested (always skipped shop, my own account).
    decision: s.decision === "skip" ? "skip" : solo || s.decision === "personal" ? "personal" : "shared",
    remember: false,
  };
}

const DRAFT_KEYS = ["include", "category", "description", "decision", "remember"] as const;

/** `changes` over `draft`, left to right; null and absent fields leave what is below them. */
export function applyChanges(draft: Draft, ...changes: (DraftChange | null | undefined)[]): Draft {
  const out: Record<string, unknown> = { ...draft };
  for (const change of changes) {
    if (!change) continue;
    for (const k of DRAFT_KEYS) if (change[k] !== undefined && change[k] !== null) out[k] = change[k];
  }
  return out as unknown as Draft;
}

/** Remember needs a shop name to remember, and is never offered on money in (a refund). */
export function canRemember(row: DraftableRow): boolean {
  return row.direction !== "in" && row.shop_key !== "";
}

/**
 * What to save for a change the person made: a value equal to the suggestion is saved as null
 * ("as suggested"), so it keeps following it. A change the row cannot take is left out.
 */
export function changeToSave(row: DraftableRow, patch: Partial<Draft>, solo = false): DraftChange {
  const start = draftFromSuggestion(row, solo);
  if (!start) return {};
  const out: Record<string, unknown> = {};
  for (const k of DRAFT_KEYS) {
    if (patch[k] === undefined) continue;
    if (k === "decision" && row.direction === "in" && patch.decision !== "skip") continue;
    if (k === "remember" && patch.remember && !canRemember(row)) continue;
    out[k] = patch[k] === start[k] ? null : patch[k];
  }
  return out as DraftChange;
}

/** One item of `POST bank-rows/drafts`: Include names the flag the person saw when ticking. */
export function draftItem(row: { id: number; flag_key?: string }, change: DraftChange): Record<string, unknown> {
  return { row: row.id, ...change, ...(change.include ? { seen_flag: row.flag_key ?? "" } : {}) };
}

/** Why Skip is suggested, in words; null when it is not. */
export function skipHint(s: { skip_reason?: string | null } | null): string | null {
  if (s?.skip_reason === "always_skip") return "You always skip this shop";
  if (s?.skip_reason === "own_account") return "Transfer between my own accounts";
  return null;
}

/** The split a draft shows and sends: the phone's `rowChoice` on the draft's category. */
export function draftTriple(
  row: DraftableRow,
  draft: Draft,
  categorySplits: Record<string, { preset: string; params: Params }>,
  solo = false,
): Triple | null {
  return row.suggestion ? rowChoice(row.suggestion, categorySplits, draft.category, solo) : null;
}

/** Why an included draft cannot be sent yet; null when it can. */
export function draftProblem(draft: Draft, triple: Triple | null): string | null {
  if (!draft.include || draft.decision === "skip") return null;
  if (!triple) return "No shared split for this category";
  if (!draft.description.trim()) return "Add a description";
  return null;
}

// ---- 062: include / exclude every shown row at once ----

export type IncludeState = "all" | "none" | "some";

/**
 * Rows "Include all shown" may tick. A flagged row (040/041) needs a conscious include, and an
 * included money-in row (060) is sent as a Skip — a sweep must do neither.
 */
export function includableByAll(row: DraftableRow): boolean {
  return !isFlagged(row) && row.direction !== "in";
}

/**
 * The header box's state over the COUNTED rows: the shown rows `includableByAll` allows plus any
 * other shown row the person ticked by hand. Counting every shown row would read "some" forever
 * while a flagged row is in view, because "Include all" leaves it excluded.
 */
export function includeState<R extends DraftableRow>(rows: R[], draftOf: (r: R) => Draft): IncludeState {
  const counted = rows.filter((r) => includableByAll(r) || draftOf(r).include);
  const on = counted.filter((r) => draftOf(r).include).length;
  if (on === 0) return "none";
  return on === counted.length ? "all" : "some";
}

/** The rows a header / menu action patches with `{ include }` — and nothing else of the draft. */
export function includeTargets<R extends DraftableRow>(rows: R[], include: boolean): R[] {
  return include ? rows.filter(includableByAll) : rows;
}

/** A header / menu action's change to one draft: `include` only; Split/Skip, category, text and remember stay. */
export function withInclude(draft: Draft, include: boolean): Draft {
  return { ...draft, include };
}

/** What one click on the header box does: from all or some → exclude all shown, from none → include. */
export function headerAction(state: IncludeState): boolean {
  return state === "none";
}

/**
 * One `resolve-chosen` item: the phone's `resolveBody` plus the row id, and `add_anyway: true`
 * only for a row that is flagged while the person includes it to add (the server re-checks every
 * other); a Skip adds nothing, so it never needs it.
 */
export function chosenItem(rowId: number, draft: Draft, triple: Triple, flagged: boolean): Record<string, unknown> {
  const skip = draft.decision === "skip";
  const body = resolveBody(draft.decision, triple, draft.remember, skip ? undefined : draft.description.trim());
  return { row: rowId, ...body, ...(flagged && !skip ? { add_anyway: true } : {}) };
}

export type DraftFilter = "all" | "uncategorised" | "duplicates" | "new_shops";

export const DRAFT_FILTERS: { filter: DraftFilter; label: string }[] = [
  { filter: "all", label: "All" },
  { filter: "uncategorised", label: "Only uncategorised" },
  { filter: "duplicates", label: "Only duplicates" },
  { filter: "new_shops", label: "Only new shops" },
];

/**
 * Uncategorised = still on the server's default category (`basis: none`, unchanged); duplicates =
 * either flag; new shops = no shop rule and no history (`basis: none`).
 */
export function matchesFilter(row: DraftableRow, draft: Draft, filter: DraftFilter): boolean {
  const s = row.suggestion;
  if (filter === "all") return true;
  if (filter === "duplicates") return isFlagged(row);
  // A suggested Skip (064) is neither a new shop nor waiting for a category.
  if (!s || s.skip_reason) return false;
  if (filter === "new_shops") return s.basis === "none";
  return s.basis === "none" && draft.category === s.category;
}

/** Per-currency sums of row amounts, in first-seen order. */
export function sumByCurrency(rows: { amount_cents: number; currency: string; payment?: PaymentLike | null }[]): CurrencyTotal[] {
  const out = new Map<string, number>();
  const add = (currency: string, cents: number) => out.set(currency, (out.get(currency) ?? 0) + cents);
  for (const r of rows) {
    const p = r.payment;
    // 061: a merged payment counts once, as what the shop got; without a rate, part by part.
    if (p?.merged) {
      if (p.original_amount_cents !== null && p.original_currency) add(p.original_currency, p.original_amount_cents);
      else for (const part of p.parts) add(part.currency, part.amount_cents);
      continue;
    }
    add(r.currency, r.amount_cents);
  }
  return [...out].map(([currency, cents]) => ({ currency, cents }));
}

// ---- 064: what Remember would change, and rows that disagree ----

export interface OutcomeContext {
  me: number;
  memberIds: number[];
  categoryName: (id: number) => string;
}

const stable = (v: unknown): string =>
  v && typeof v === "object" && !Array.isArray(v)
    ? `{${Object.entries(v as Params)
        .sort(([a], [b]) => (a < b ? -1 : 1))
        .map(([k, x]) => `${k}:${stable(x)}`)
        .join(",")}}`
    : JSON.stringify(v);

const decisionName = (d: Decision) => (d === "skip" ? "Always skip" : d === "personal" ? "Personal" : "Shared");
const ruleDecision = (r: SavedRule): Decision => (r.action === "skip" ? "skip" : r.preset === "personal" ? "personal" : "shared");

/** "Shared · 50/50 · Groceries": what a rule or a remembered row stands for. */
function outcomeText(decision: Decision, preset: string, params: Params, category: string, ctx: OutcomeContext): string {
  if (decision === "skip") return "Always skip";
  if (decision === "personal") return `Personal · ${category}`;
  return `Shared · ${splitLabel(preset, params, ctx.me, ctx.memberIds)} · ${category}`;
}

export function ruleText(rule: SavedRule, ctx: OutcomeContext): string {
  return outcomeText(ruleDecision(rule), rule.preset, rule.params, rule.category_name ?? "", ctx);
}

/** Only the parts that differ between the saved rule and the row: "Shared → Personal"; "" = the same. */
function difference(rule: SavedRule, draft: Draft, triple: Triple | null, ctx: OutcomeContext): string {
  const from = ruleDecision(rule);
  if (from !== draft.decision) return `${decisionName(from)} → ${decisionName(draft.decision)}`;
  if (from === "skip") return "";
  const parts: string[] = [];
  if (from === "shared" && triple && (triple.preset !== rule.preset || stable(triple.params) !== stable(rule.params))) {
    parts.push(`${splitLabel(rule.preset, rule.params, ctx.me, ctx.memberIds)} → ${splitLabel(triple.preset, triple.params, ctx.me, ctx.memberIds)}`);
  }
  if (draft.category !== rule.category) parts.push(`${rule.category_name ?? ""} → ${ctx.categoryName(draft.category)}`);
  return parts.join(", ");
}

/** The line under a ticked Remember that would change what is saved for the shop; null when nothing changes. */
export function rememberChange(row: DraftableRow, draft: Draft, triple: Triple | null, ctx: OutcomeContext): string | null {
  const rule = row.saved_rule;
  if (!draft.remember || !rule) return null;
  const diff = difference(rule, draft, triple, ctx);
  if (!diff) return null;
  if (rule.exact) return `Will change the saved rule: ${diff}`;
  const sameAction = (rule.action === "skip") === (draft.decision === "skip");
  if (rule.same_shop && !sameAction) return `Will replace the saved rule for ‘${rule.match_text}’: ${diff}`;
  if (rule.outranks && draft.decision !== "skip") return `The saved rule ‘${rule.match_text}’ is longer, so it will still decide this shop: ${ruleText(rule, ctx)}`;
  return `Will add a rule for ‘${row.shop_text ?? ""}’, used instead of ‘${rule.match_text}’: ${diff}`;
}

export interface RememberOption {
  key: string;
  label: string;
  rows: number[];
}

export interface RememberConflict {
  shopKey: string;
  shop: string;
  options: RememberOption[];
}

/** Shops whose included rows with Remember ticked do not agree, in the order they are shown. */
export function rememberConflicts<R extends DraftableRow & { id: number }>(rows: R[], draftOf: (r: R) => Draft, tripleOf: (r: R) => Triple | null, ctx: OutcomeContext): RememberConflict[] {
  const shops = new Map<string, RememberConflict>();
  for (const r of rows) {
    const d = draftOf(r);
    if (!d.include || !d.remember || !r.shop_key || !canRemember(r)) continue;
    const t = d.decision === "skip" ? null : tripleOf(r);
    const split = d.decision === "shared" ? `${t?.preset}|${stable(t?.params ?? {})}` : "";
    const key = d.decision === "skip" ? "skip" : `${d.decision}|${d.category}|${split}`;
    const shop = shops.get(r.shop_key) ?? { shopKey: r.shop_key, shop: r.shop_text || r.shop_key, options: [] };
    const option = shop.options.find((o) => o.key === key);
    if (option) option.rows.push(r.id);
    else shop.options.push({ key, label: outcomeText(d.decision, t?.preset ?? "", t?.params ?? {}, ctx.categoryName(d.category), ctx), rows: [r.id] });
    shops.set(r.shop_key, shop);
  }
  return [...shops.values()].filter((s) => s.options.length > 1);
}

/** The import items with Remember kept only on the rows of each shop's chosen answer; nothing else changes. */
export function keepChosenRemember<I extends Record<string, unknown>>(items: I[], conflicts: RememberConflict[], chosen: Record<string, string>): I[] {
  const drop = new Set(conflicts.flatMap((c) => c.options.filter((o) => o.key !== chosen[c.shopKey]).flatMap((o) => o.rows)));
  return items.map((i) => {
    if (!drop.has(i.row as number)) return i;
    const { remember: _dropped, ...rest } = i;
    return { ...rest, ...(i.decision === "skip" ? {} : { remember: false }) } as unknown as I;
  });
}
