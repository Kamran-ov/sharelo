import { EXACT_REASON, FOREIGN_REASON, PAYERS_REASON, inlineAmountBlock } from "./inlineAmount";

describe("inlineAmountBlock (053)", () => {
  test("test_inline_amount_block_reasons", () => {
    expect(inlineAmountBlock({ split_type: "exact", payerCount: 1, foreign: false })).toBe(EXACT_REASON);
    expect(inlineAmountBlock({ split_type: "equal", payerCount: 2, foreign: false })).toBe(PAYERS_REASON);
    expect(inlineAmountBlock({ split_type: "equal", payerCount: 1, foreign: true })).toBe(FOREIGN_REASON);
  });

  test("test_inline_amount_block_allows_reproducible_splits", () => {
    for (const split_type of ["equal", "personal", "full_for_other", "percentage", "shares"]) {
      expect(inlineAmountBlock({ split_type, payerCount: 1, foreign: false })).toBeNull();
    }
  });
});
