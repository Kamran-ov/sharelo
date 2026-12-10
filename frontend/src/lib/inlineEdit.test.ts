import { EXACT_REASON, FOREIGN_REASON, inlineBlock, PAYERS_REASON, SOLO_REASON, splitChoices, whoOfRow, type RowShape } from "./inlineEdit";

const base: RowShape = { split_type: "equal", payerCount: 1, foreign: false, who: "half" };
const group = { is_solo: false };

// 057 §4: each row of the plan's table → ok / refuse / panel + focus.
test.each([
  ["amount", {}, { kind: "ok" }],
  ["amount", { split_type: "exact", who: null }, { kind: "refuse", reason: EXACT_REASON }],
  ["amount", { payerCount: 2 }, { kind: "refuse", reason: PAYERS_REASON }],
  ["amount", { foreign: true }, { kind: "refuse", reason: FOREIGN_REASON }],
  ["payer", {}, { kind: "ok" }],
  ["payer", { split_type: "personal", who: "personal" }, { kind: "ok" }],
  ["payer", { payerCount: 2 }, { kind: "panel", focus: "payer" }],
  ["payer", { split_type: "exact", who: null }, { kind: "panel", focus: "payer" }],
  ["split", {}, { kind: "ok" }],
  ["split", { split_type: "full_for_other", who: "all_other" }, { kind: "ok" }],
  ["split", { split_type: "percentage", who: "custom" }, { kind: "panel", focus: "split" }],
  ["split", { split_type: "exact", who: null }, { kind: "panel", focus: "split" }],
  ["split", { split_type: "shares", who: "half" }, { kind: "panel", focus: "split" }],
  ["split", { split_type: "equal", who: null }, { kind: "panel", focus: "split" }],
] as const)("%s with %j → %j", (field, over, verdict) => {
  expect(inlineBlock(field, { ...base, ...over } as RowShape, group)).toEqual(verdict);
});

test("a solo group refuses payer and split but keeps the amount rule", () => {
  const solo = { is_solo: true };
  expect(inlineBlock("payer", base, solo)).toEqual({ kind: "refuse", reason: SOLO_REASON });
  expect(inlineBlock("split", base, solo)).toEqual({ kind: "refuse", reason: SOLO_REASON });
  expect(inlineBlock("amount", base, solo)).toEqual({ kind: "ok" });
});

test("split choices follow the form for the group's size", () => {
  expect(splitChoices(2, "Bea").map((c) => c.who)).toEqual(["half", "personal", "all_other"]);
  expect(splitChoices(2, "Bea")[2].label).toBe("All Bea");
  expect(splitChoices(3, "x").map((c) => c.who)).toEqual(["equal", "personal"]);
  expect(whoOfRow("custom")).toBe("");
  expect(whoOfRow(null)).toBe("");
  expect(whoOfRow("half")).toBe("half");
});
