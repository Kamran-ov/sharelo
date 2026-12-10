import { expect, test } from "vitest";

import { chosenItem, draftFromSuggestion, draftProblem, draftTriple, matchesFilter } from "./bankImport";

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
  // Skip sends the decision only.
  expect(chosenItem(7, { ...shared, decision: "skip", remember: true }, draftTriple(row(), shared, splits)!, false)).toEqual({ row: 7, decision: "skip" });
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
