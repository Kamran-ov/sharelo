import { expect, test } from "vitest";

import { applyChanges, canRemember, changeToSave, chosenItem, decidedLine, draftItem, keepChosenRemember, rememberChange, rememberConflicts, skipHint, type SavedRule, draftFromSuggestion, headerAction, includableByAll, includeState, includeTargets, withInclude, type Draft, draftProblem, draftTriple, lastUploadNotice, matchesFilter, partLine, paymentAmount, paymentLabel, reviewOrder, sumByCurrency, uploadLine } from "./bankImport";
import { MERGED_PAYMENT } from "./bankPaymentFixture";

const suggestion = { category: 12, category_name: "Groceries", decision: "shared", preset: "percentage", params: { basis_points: { "1": 6000, "2": 4000 } }, basis: "rule", rule: 3, description: "Esselunga", times_used: 0 };
const splits = { "12": { preset: "equal", params: {} }, "11": { preset: "full_for_other", params: { other: 2 } } };
const row = (over: Record<string, unknown> = {}) => ({ id: 7, suggestion, possibly_recorded: null, possibly_reimported: null, ...over });

test("test_draft_from_suggestion_shared_personal_flagged", () => {
  // Shared: included, the suggestion's category, description and its own split.
  const shared = draftFromSuggestion(row())!;
  expect(shared).toEqual({ include: true, category: 12, description: "Esselunga", decision: "shared", remember: false });
  expect(draftTriple(row(), shared, splits)).toEqual({ category: 12, preset: "percentage", params: suggestion.params });
  expect(chosenItem(7, shared, draftTriple(row(), shared, splits)!, false)).toEqual({
    row: 7,
    decision: "shared",
    category: 12,
    preset: "percentage",
    params: suggestion.params,
    remember: false,
    description: "Esselunga",
  });
  // Another category takes that category's Shared split, as the phone card does.
  expect(draftTriple(row(), { ...shared, category: 11 }, splits)).toEqual({ category: 11, preset: "full_for_other", params: { other: 2 } });
  expect(draftTriple(row(), { ...shared, category: 99 }, splits)).toBeNull();
  expect(draftProblem({ ...shared, category: 99 }, null)).toBe("No shared split for this category");

  // Personal: the decision follows the suggestion; the item carries no split.
  const personalRow = row({ suggestion: { ...suggestion, decision: "personal" } });
  const personal = draftFromSuggestion(personalRow)!;
  expect(personal.decision).toBe("personal");
  expect(chosenItem(7, { ...personal, remember: true }, draftTriple(personalRow, personal, splits)!, false)).toEqual({ row: 7, decision: "personal", category: 12, remember: true, description: "Esselunga" });
  // Solo groups only add personal expenses.
  expect(draftFromSuggestion(row(), true)!.decision).toBe("personal");

  // Flagged (either flag): starts excluded; once included it is sent with add_anyway.
  const recorded = row({ possibly_recorded: { expense: 55 } });
  expect(draftFromSuggestion(recorded)!.include).toBe(false);
  expect(draftFromSuggestion(row({ possibly_reimported: { row: 3 } }))!.include).toBe(false);
  expect(chosenItem(7, { ...shared, include: true }, draftTriple(recorded, shared, splits)!, true)).toMatchObject({ row: 7, add_anyway: true });
  // Skip sends the decision only; with Remember it means "always skip this shop" (064).
  expect(chosenItem(7, { ...shared, decision: "skip" }, draftTriple(row(), shared, splits)!, false)).toEqual({ row: 7, decision: "skip" });
  expect(chosenItem(7, { ...shared, decision: "skip", remember: true }, draftTriple(row(), shared, splits)!, false)).toEqual({ row: 7, decision: "skip", remember: true });
  // No suggestion: a decided row has no draft.
  expect(draftFromSuggestion(row({ suggestion: null }))).toBeNull();

  // Filters.
  const fresh = row({ suggestion: { ...suggestion, basis: "none" } });
  const freshDraft = draftFromSuggestion(fresh)!;
  expect(matchesFilter(fresh, freshDraft, "uncategorised")).toBe(true);
  expect(matchesFilter(fresh, { ...freshDraft, category: 11 }, "uncategorised")).toBe(false);
  expect(matchesFilter(fresh, freshDraft, "new_shops")).toBe(true);
  expect(matchesFilter(row(), shared, "new_shops")).toBe(false);
  expect(matchesFilter(recorded, shared, "duplicates")).toBe(true);
  expect(matchesFilter(row(), shared, "duplicates")).toBe(false);
});

// ---- 061: one payment paid from several balances ----

test("lastUploadNotice names the identical line and the joined part, else nothing", () => {
  expect(lastUploadNotice({ skipped: { identical_line: 1 }, joined_earlier: 0 })).toBe("Last upload: 1 identical line skipped");
  expect(lastUploadNotice({ skipped: { identical_line: 2 }, joined_earlier: 1 })).toBe("Last upload: 2 identical lines skipped · 1 line is another part of a payment imported before, added as its own row");
  expect(lastUploadNotice({ skipped: { money_in: 3 }, joined_earlier: 0 })).toBeNull();
  expect(lastUploadNotice(null)).toBeNull();
});

test("paymentLabel: merged reads the balances, a part alone reads n/N", () => {
  expect(paymentLabel(MERGED_PAYMENT)).toBe("Paid from 2 balances");
  expect(paymentLabel({ ...MERGED_PAYMENT, merged: false, part: 2, parts: [] })).toBe("part 2/2");
  expect(partLine(MERGED_PAYMENT.parts[1])).toBe("20.71 EUR");
});

test("paymentAmount shows the shop total and the expense amount; without a rate the parts", () => {
  const row = { amount_cents: 2257100, currency: "VND", payment: MERGED_PAYMENT };
  expect(paymentAmount(row, "EUR")).toEqual({ main: "660,000.00 VND", converted: "21.46 EUR" });
  const noRate = { ...MERGED_PAYMENT, amount_cents: null, original_amount_cents: null, original_currency: null };
  expect(paymentAmount({ ...row, payment: noRate }, "EUR")).toEqual({ main: "22,571.00 VND + 20.71 EUR", converted: null });
  const inGroup = { ...MERGED_PAYMENT, original_amount_cents: null, original_currency: null };
  expect(paymentAmount({ ...row, payment: inGroup }, "EUR")).toEqual({ main: "21.46 EUR", converted: null });
  expect(paymentAmount({ amount_cents: 1250, currency: "EUR", payment: null }, "EUR")).toEqual({ main: "12.50 EUR", converted: null });
});

test("sumByCurrency counts a merged payment once, as the shop got it", () => {
  const rows = [
    { amount_cents: 2257100, currency: "VND", payment: MERGED_PAYMENT },
    { amount_cents: 1250, currency: "EUR", payment: null },
  ];
  expect(sumByCurrency(rows)).toEqual([
    { currency: "VND", cents: 66000000 },
    { currency: "EUR", cents: 1250 },
  ]);
});

test("uploadLine mentions a part joined to an earlier payment", () => {
  expect(uploadLine({ created: 1, duplicate: 0, skipped: {}, before_start: 0, joined_earlier: 1 })).toBe("1 new to review, 0 already imported, 1 line is another part of a payment imported before, added as its own row");
});

test("reviewOrder keeps a payment's parts together in part order", () => {
  const p = (part: number) => ({ key: "bkref:9:X", part });
  const rows = [
    { id: 3, date: "2026-11-05", payment: p(1) },
    { id: 1, date: "2026-11-05", payment: p(2) },
    { id: 2, date: "2026-11-05", payment: null },
    { id: 9, date: "2026-11-04", payment: null },
  ];
  expect([...rows].sort(reviewOrder).map((r) => r.id)).toEqual([9, 2, 3, 1]);
});

// ---- 062: include / exclude every shown row ----

const recordedFlag = { expense: 5, description: "x", date: "2026-11-01", amount_cents: 1, currency: "EUR" };
const plain = (id: number) => ({ ...row({ id }), direction: "out" });
const flaggedRow = { ...row({ id: 90, possibly_recorded: recordedFlag }), direction: "out" };
const moneyIn = { ...row({ id: 91 }), direction: "in" };

function draftsFor(rows: { id: number }[], include: Record<number, boolean>) {
  const all = [...rows] as ReturnType<typeof plain>[];
  const map = new Map<number, Draft>();
  for (const r of all) map.set(r.id, { ...draftFromSuggestion(r)!, include: include[r.id] ?? false });
  return (r: { id: number }) => map.get(r.id)!;
}

test("test_include_state_is_all_none_or_some_over_the_counted_rows", () => {
  const rows = [plain(1), plain(2)];
  expect(includeState(rows, draftsFor(rows, { 1: true, 2: true }))).toBe("all");
  expect(includeState(rows, draftsFor(rows, {}))).toBe("none");
  expect(includeState(rows, draftsFor(rows, { 1: true }))).toBe("some");
  expect(includeState([], draftsFor([], {}))).toBe("none");
  expect(headerAction("none")).toBe(true);
  expect(headerAction("some")).toBe(false);
  expect(headerAction("all")).toBe(false);
});

test("test_include_state_reads_all_after_include_all_with_a_flagged_row_in_view", () => {
  const rows = [plain(1), plain(2), flaggedRow, moneyIn];
  const targets = includeTargets(rows, true);
  const ticked = Object.fromEntries(targets.map((r) => [r.id, true]));
  const draftOf = draftsFor(rows, ticked);
  expect(draftOf(flaggedRow).include).toBe(false);
  expect(draftOf(moneyIn).include).toBe(false);
  expect(includeState(rows, draftOf)).toBe("all");
});

test("test_include_state_counts_a_flagged_row_once_ticked_by_hand", () => {
  const rows = [plain(1), flaggedRow];
  // Flagged ticked by hand, the plain row not: the header tells the truth — some.
  expect(includeState(rows, draftsFor(rows, { 90: true }))).toBe("some");
  expect(includeState(rows, draftsFor(rows, { 1: true, 90: true }))).toBe("all");
  // Only non-includable rows shown and none ticked: nothing counted, none.
  expect(includeState([flaggedRow], draftsFor([flaggedRow], {}))).toBe("none");
});

test("test_include_all_skips_flagged_and_money_in_rows", () => {
  const rows = [plain(1), flaggedRow, moneyIn];
  expect(includeTargets(rows, true).map((r) => r.id)).toEqual([1]);
  expect(includableByAll(flaggedRow)).toBe(false);
  expect(includableByAll(moneyIn)).toBe(false);
  expect(includableByAll({ ...row({ possibly_reimported: { row: 1 } }), direction: "out" })).toBe(false);
});

test("test_include_all_ticks_every_other_shown_row", () => {
  const rows = [plain(1), plain(2), plain(3)];
  expect(includeTargets(rows, true).map((r) => r.id)).toEqual([1, 2, 3]);
  // Exclude reaches every shown row, flagged and money in too.
  expect(includeTargets([plain(1), flaggedRow, moneyIn], false).map((r) => r.id)).toEqual([1, 90, 91]);
});

test("test_include_patch_never_changes_decision_category_description_or_remember", () => {
  const d: Draft = { include: true, category: 11, description: "Edited", decision: "skip", remember: true };
  expect(withInclude(d, false)).toEqual({ ...d, include: false });
  expect(withInclude({ ...d, include: false, decision: "personal" }, true)).toEqual({ ...d, decision: "personal", include: true });
});

// ---- 064: drafts, always skip, what Remember changes, rows that disagree ----

const ctx = { me: 1, memberIds: [1, 2], categoryName: (id: number) => ({ 11: "Dining out", 12: "Groceries" })[id] ?? "" };
const rule = (over: Partial<SavedRule> = {}): SavedRule => ({ match_text: "Esselunga", action: "add", category: 12, category_name: "Groceries", preset: "equal", params: {}, exact: true, same_shop: true, outranks: false, ...over });
const half = { category: 12, preset: "equal", params: {} };
const shopRow = (id: number, over: Record<string, unknown> = {}) => ({ ...row({ suggestion: { ...suggestion, preset: "equal", params: {} } }), id, shop_key: "esselunga", shop_text: "Esselunga", saved_rule: null as SavedRule | null, ...over });
const draft = (over: Partial<Draft> = {}): Draft => ({ include: true, category: 12, description: "Esselunga", decision: "shared", remember: true, ...over });

test("test_only_what_differs_from_the_suggestion_is_saved", () => {
  expect(changeToSave(row(), { description: "Food", category: 12 })).toEqual({ description: "Food", category: null });
  expect(changeToSave(row(), { include: true })).toEqual({ include: null });
  expect(changeToSave(row(), { include: false })).toEqual({ include: false });
  // A flagged row starts excluded, so a tick is a change; it names the flag that was on screen.
  const flagged = row({ possibly_recorded: { expense: 5 }, flag_key: "expense:5" });
  expect(draftItem(flagged as unknown as { id: number; flag_key: string }, changeToSave(flagged, { include: true }))).toEqual({ row: 7, include: true, seen_flag: "expense:5" });
  // Money in: only Skip, never remembered.
  expect(changeToSave(row({ direction: "in" }), { decision: "personal", remember: true })).toEqual({});
});

test("test_saved_draft_and_unsaved_change_lie_over_the_suggestion", () => {
  const start = draftFromSuggestion(row())!;
  expect(applyChanges(start, { description: "Saved", category: null }, { description: "Typing" })).toEqual({ ...start, description: "Typing" });
  expect(applyChanges(start, null, undefined)).toEqual(start);
  expect(applyChanges(start, { description: "", include: false })).toMatchObject({ description: "", include: false });
});

test("test_a_suggested_skip_starts_included_and_says_why", () => {
  const own = row({ suggestion: { ...suggestion, decision: "skip", basis: "none", skip_reason: "own_account" } });
  expect(draftFromSuggestion(own)).toMatchObject({ include: true, decision: "skip" });
  expect(skipHint(own.suggestion as unknown as { skip_reason: string })).toBe("Transfer between my own accounts");
  expect(matchesFilter(own, draftFromSuggestion(own)!, "new_shops")).toBe(false);
  expect(decidedLine("skipped", null, "always_skip")).toBe("Always skipped");
  expect(decidedLine("skipped", null, "")).toBe("Skipped");
  expect(uploadLine({ created: 1, duplicate: 0, skipped: {}, before_start: 0, always_skipped: 3 })).toContain("3 always skipped");
});

test("test_remember_needs_a_shop_name_and_money_out", () => {
  expect(canRemember(shopRow(1))).toBe(true);
  expect(canRemember(shopRow(1, { shop_key: "" }))).toBe(false);
  expect(canRemember(shopRow(1, { direction: "in" }))).toBe(false);
});

test("test_remember_change_names_only_what_differs", () => {
  const say = (r: SavedRule, d: Partial<Draft>, triple = half) => rememberChange(shopRow(1, { saved_rule: r }), draft(d), triple, ctx);
  expect(say(rule(), { decision: "personal" })).toBe("Will change the saved rule: Shared → Personal");
  expect(say(rule(), { category: 11 }, { ...half, category: 11 })).toBe("Will change the saved rule: Groceries → Dining out");
  expect(say(rule({ preset: "percentage", params: { basis_points: { "1": 7000, "2": 3000 } } }), {})).toBe("Will change the saved rule: 70/30 → 50/50");
  // The same answer, or Remember not ticked, or nothing saved: no line.
  expect(say(rule(), {})).toBeNull();
  expect(say(rule({ preset: "percentage", params: { basis_points: { "2": 4000, "1": 6000 } } }), {}, { category: 12, preset: "percentage", params: { basis_points: { "1": 6000, "2": 4000 } } })).toBeNull();
  expect(say(rule(), { decision: "personal", remember: false })).toBeNull();
  expect(rememberChange(shopRow(1), draft(), half, ctx)).toBeNull();
});

test("test_a_containing_rule_is_added_to_not_changed", () => {
  const long = { shop_text: "Esselunga Bio", saved_rule: rule({ exact: false, same_shop: false }) };
  expect(rememberChange(shopRow(1, long), draft({ decision: "personal" }), half, ctx)).toBe("Will add a rule for ‘Esselunga Bio’, used instead of ‘Esselunga’: Shared → Personal");
  // The other action ends the rules of the same shop.
  const other = { shop_text: "ESSELUNGA 12", saved_rule: rule({ match_text: "Esselunga Milano", exact: false }) };
  expect(rememberChange(shopRow(1, other), draft({ decision: "skip" }), half, ctx)).toBe("Will replace the saved rule for ‘Esselunga Milano’: Shared → Always skip");
  // A longer rule on the description keeps deciding (021), so nothing false is promised.
  const longer = { saved_rule: rule({ match_text: "issued by esselunga", exact: false, same_shop: false, outranks: true }) };
  expect(rememberChange(shopRow(1, longer), draft({ decision: "personal" }), half, ctx)).toContain("will still decide this shop");
});

const conflictsOf = (rows: ReturnType<typeof shopRow>[], drafts: Record<number, Draft>) => rememberConflicts(rows, (r) => drafts[r.id], () => half, ctx);

test("test_two_disagreeing_remember_rows_are_reported", () => {
  const found = conflictsOf([shopRow(1), shopRow(2), shopRow(3)], { 1: draft(), 2: draft({ decision: "personal" }), 3: draft() });
  expect(found).toHaveLength(1);
  expect(found[0].shop).toBe("Esselunga");
  expect(found[0].options.map((o) => [o.label, o.rows])).toEqual([
    ["Shared · 50/50 · Groceries", [1, 3]],
    ["Personal · Groceries", [2]],
  ]);
  // Another category, or Always skip, is a disagreement too.
  expect(conflictsOf([shopRow(1), shopRow(2)], { 1: draft(), 2: draft({ category: 11 }) })).toHaveLength(1);
  expect(conflictsOf([shopRow(1), shopRow(2)], { 1: draft(), 2: draft({ decision: "skip" }) })).toHaveLength(1);
});

test("test_agreeing_rows_are_not", () => {
  expect(conflictsOf([shopRow(1), shopRow(2)], { 1: draft(), 2: draft({ description: "Other words" }) })).toEqual([]);
  // Two skips agree whatever category they still carry.
  expect(conflictsOf([shopRow(1), shopRow(2)], { 1: draft({ decision: "skip" }), 2: draft({ decision: "skip", category: 11 }) })).toEqual([]);
  expect(conflictsOf([shopRow(1), shopRow(2, { shop_key: "coop" })], { 1: draft(), 2: draft({ decision: "personal" }) })).toEqual([]);
});

test("test_a_row_without_remember_or_include_never_conflicts", () => {
  expect(conflictsOf([shopRow(1), shopRow(2)], { 1: draft(), 2: draft({ decision: "personal", remember: false }) })).toEqual([]);
  expect(conflictsOf([shopRow(1), shopRow(2)], { 1: draft(), 2: draft({ decision: "personal", include: false }) })).toEqual([]);
});

test("test_only_the_chosen_row_sends_remember", () => {
  const drafts = { 1: draft(), 2: draft({ decision: "personal" }), 3: draft({ decision: "skip" }) };
  const rows = [shopRow(1), shopRow(2), shopRow(3)];
  const items = rows.map((r) => chosenItem(r.id, drafts[r.id as 1 | 2 | 3], half, false));
  const found = conflictsOf(rows, drafts);
  const personal = found[0].options.find((o) => o.label.startsWith("Personal"))!.key;
  expect(keepChosenRemember(items, found, { esselunga: personal })).toEqual([{ ...items[0], remember: false }, items[1], { row: 3, decision: "skip" }]);
});

test("test_a_rule_that_outranks_remember_is_said_to_keep_deciding", () => {
  const longer = shopRow(1, { saved_rule: rule({ match_text: "issued by esselunga", exact: false, same_shop: false, outranks: true }) });
  expect(rememberChange(longer, draft({ decision: "personal" }), half, ctx)).toBe("The saved rule ‘issued by esselunga’ is longer, so it will still decide this shop: Shared · 50/50 · Groceries");
  // Always skip does win over a contained rule, whatever its length.
  expect(rememberChange(longer, draft({ decision: "skip" }), half, ctx)).toBe("Will add a rule for ‘Esselunga’, used instead of ‘issued by esselunga’: Shared → Always skip");
  // Not longer: Remember takes effect, and the line promises exactly that.
  const shorter = shopRow(1, { shop_text: "Esselunga Bio", saved_rule: rule({ exact: false, same_shop: false }) });
  expect(rememberChange(shorter, draft({ decision: "personal" }), half, ctx)).toBe("Will add a rule for ‘Esselunga Bio’, used instead of ‘Esselunga’: Shared → Personal");
});
