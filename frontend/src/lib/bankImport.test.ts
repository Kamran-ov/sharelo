import { expect, test } from "vitest";

import { bulkConfirmText, bulkLabel, dayMonth, decidedLine, flagLine, historyHint, refusalText, reimportLine, resolveBody, resultLine, REVIEW_CHIPS, reviewState, rowChoice, serverMessage, splitLabel, uploadLine } from "./bankImport";

const ME = 1;
const MEMBERS = [1, 2];
const GROCERIES = 12;
const DINING = 11;
const GENERAL = 21;

// A rule says Groceries 50/50; Dining out's own default is 70/30 for me.
const suggestion = { category: GROCERIES, preset: "equal", params: {} };
const seventyThirty = { basis_points: { "1": 7000, "2": 3000 } };
const categorySplits = {
  [GROCERIES]: { preset: "full_for_other", params: {} }, // differs from the rule on purpose
  [DINING]: { preset: "percentage", params: seventyThirty },
  [GENERAL]: { preset: "equal", params: {} },
};

test("test_changed_category_label_and_body_use_the_server_split", () => {
  const triple = rowChoice(suggestion, categorySplits, DINING)!;
  expect(triple).toEqual({ category: DINING, preset: "percentage", params: seventyThirty });
  expect(splitLabel(triple.preset, triple.params, ME, MEMBERS)).toBe("70/30");
  expect(resolveBody("shared", triple, false)).toEqual({
    decision: "shared",
    category: DINING,
    preset: "percentage",
    params: seventyThirty,
    remember: false,
  });
});

test("test_changing_back_to_suggested_category_restores_the_suggested_split", () => {
  const away = rowChoice(suggestion, categorySplits, DINING)!;
  expect(away.preset).toBe("percentage");
  const back = rowChoice(suggestion, categorySplits, GROCERIES)!;
  // The rule's own split, not categorySplits[Groceries]: same rule as resolve_row step 3.
  expect(back).toEqual({ category: GROCERIES, preset: "equal", params: {} });
  expect(splitLabel(back.preset, back.params, ME, MEMBERS)).toBe("50/50");
  expect(resolveBody("shared", back, true)).toMatchObject({ preset: "equal", params: {}, remember: true });
});

test("test_unchanged_chip_sends_the_suggestion_triple", () => {
  const triple = rowChoice(suggestion, categorySplits)!;
  expect(resolveBody("shared", triple, false)).toEqual({ decision: "shared", category: GROCERIES, preset: "equal", params: {}, remember: false });
});

test("test_category_without_server_split_offers_nothing", () => {
  expect(rowChoice(suggestion, categorySplits, 999)).toBeNull();
});

test("test_remember_is_never_sent_with_skip", () => {
  const triple = rowChoice(suggestion, categorySplits)!;
  expect(resolveBody("skip", triple, true)).toEqual({ decision: "skip" });
  expect(resolveBody("personal", triple, true)).toEqual({ decision: "personal", category: GROCERIES, remember: true });
});

test("test_result_line_per_decision", () => {
  expect(resultLine("shared", "Groceries", "50/50")).toBe("Shared · Groceries · 50/50");
  expect(resultLine("personal", "Groceries", "50/50")).toBe("Personal · Groceries");
  expect(resultLine("skip", "Groceries", "50/50")).toBe("Skipped");
});

test("test_split_label_shapes", () => {
  expect(splitLabel("equal", {}, ME, [1, 2, 3])).toBe("Equal (3)");
  expect(splitLabel("full_for_other", {}, ME, MEMBERS)).toBe("All the other");
  expect(splitLabel("percentage", { basis_points: { "1": 3333, "2": 6667 } }, ME, MEMBERS)).toBe("Custom %");
  expect(splitLabel("shares", {}, ME, MEMBERS)).toBe("Custom");
});

test("test_resolve_body_sends_description", () => {
  const triple = rowChoice(suggestion, categorySplits)!;
  expect(resolveBody("shared", triple, false, "Mercado")).toEqual({
    decision: "shared",
    category: GROCERIES,
    preset: "equal",
    params: {},
    remember: false,
    description: "Mercado",
  });
  expect(resolveBody("personal", triple, false, "Mercado")).toEqual({ decision: "personal", category: GROCERIES, remember: false, description: "Mercado" });
  expect(resolveBody("skip", triple, false, "Mercado")).toEqual({ decision: "skip" });
});

test("test_history_hint_text", () => {
  expect(historyHint({ basis: "history", times_used: 7 })).toBe("from history · used 7×");
  expect(historyHint({ basis: "rule", times_used: 3 })).toBe("from shop rule");
  expect(historyHint({ basis: "none", times_used: 0 })).toBeNull();
});

test("test_result_line_includes_description", () => {
  expect(resultLine("shared", "Groceries", "50/50", "Mercado")).toBe("Shared · Mercado · Groceries · 50/50");
  expect(resultLine("personal", "Health", "", "Farmacia")).toBe("Personal · Farmacia · Health");
});

// ---- 040 ----

test("test_bulk_label_shows_group_currency_bare_and_others_named", () => {
  const totals = [
    { currency: "USD", cents: 1100 },
    { currency: "EUR", cents: 81240 },
  ];
  expect(bulkLabel(34, totals, "EUR")).toBe("Accept 34 from your rules (812.40 + 11.00 USD)");
  expect(bulkLabel(1, [{ currency: "EUR", cents: 5 }], "EUR")).toBe("Accept 1 from your rules (0.05)");
  expect(bulkConfirmText(1, [{ currency: "EUR", cents: 4210 }], "EUR")).toBe("Add 1 expense, 42.10 in total, each with its suggested category and split.");
  expect(bulkConfirmText(5, totals, "EUR")).toContain("Add 5 expenses, 812.40 + 11.00 USD in total");
});

test("test_flag_line_reads_the_day_from_the_text", () => {
  expect(flagLine({ description: "Esselunga", date: "2026-11-12" })).toBe("Looks like Esselunga · 12 Nov you added by hand");
  expect(dayMonth("2026-01-01")).toBe("1 Jan");
  expect(dayMonth("2026-12-31")).toBe("31 Dec");
});

test("test_every_documented_refusal_code_has_words", () => {
  for (const code of ["not_pending", "row_already_resolved", "possibly_recorded", "no_confident_suggestion", "not_found", "no_rate", "duplicate_external_id"]) {
    expect(refusalText(code)).not.toBe(code);
  }
  expect(refusalText("something_new")).toBe("something_new");
});

test("test_chip_state_falls_back_to_to_review", () => {
  expect(REVIEW_CHIPS.map((c) => c.label)).toEqual(["To review", "Suggested", "Possibly added", "Done", "Skipped"]);
  expect(reviewState("done")).toBe("done");
  expect(reviewState(null)).toBe("to_review");
  expect(reviewState("all")).toBe("to_review");
});

test("test_decided_line_names_link_and_a_deleted_expense", () => {
  const result = { description: "Esselunga", category_name: "Groceries", deleted: false };
  expect(decidedLine("linked", result)).toBe("Linked to Esselunga");
  expect(decidedLine("shared", result)).toBe("Shared · Esselunga · Groceries");
  expect(decidedLine("personal", { ...result, deleted: true })).toBe("Personal · Esselunga · Groceries (expense deleted since)");
  expect(decidedLine("skipped", { ...result, description: "" })).toBe("Skipped");
});

// ---- 041 ----

test("upload line names rows before the start date only when there are some", () => {
  expect(uploadLine(4, 0, 3, 0)).toBe("4 new, 0 already imported, 3 not money out");
  expect(uploadLine(4, 0, 3, 3)).toBe("4 new, 0 already imported, 3 not money out, 3 before the start date");
});

test("a re-uploaded file shows the server message without its code", () => {
  expect(serverMessage("file_already_uploaded", "file_already_uploaded: This file was already uploaded on 3 Nov")).toBe(
    "This file was already uploaded on 3 Nov",
  );
  expect(serverMessage("file_already_uploaded", "Plain text")).toBe("Plain text");
});

test("an imported-before row names the earlier row and its upload day", () => {
  expect(reimportLine({ description: "Esselunga", date: "2026-10-02", uploaded_on: "2026-11-03" })).toBe(
    "Maybe imported before: Esselunga · 2 Oct from your 3 Nov upload",
  );
});

test("bulk refusal for a possibly re-imported row is in words", () => {
  expect(refusalText("possibly_reimported")).toBe("may repeat a row you uploaded before");
});
