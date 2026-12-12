// Ticket 061 test data shared by the phone and desktop review tests: the Wise fixture's VND
// payment (22,571 VND + 20.71 EUR → one 21.46 EUR expense, original 660,000 VND).
export const MERGED_PAYMENT = {
  key: "bkref:9:CARD_TRANSACTION-3781165441",
  merged: true,
  part: 1,
  of: 2,
  parts: [
    { id: 7, part: 1, amount_cents: 2257100, currency: "VND", shop_amount_cents: 2257100, shop_currency: "VND" },
    { id: 8, part: 2, amount_cents: 2071, currency: "EUR", shop_amount_cents: 63742900, shop_currency: "VND" },
  ],
  amount_cents: 2146 as number | null,
  original_amount_cents: 66000000 as number | null,
  original_currency: "VND" as string | null,
};

export interface LastUpload {
  batch: number;
  label: string;
  uploaded_at: string;
  skipped: Record<string, number>;
  joined_earlier: number;
}

export const LAST_UPLOAD: LastUpload = { batch: 4, label: "wise.csv", uploaded_at: "2026-12-12T09:00:00Z", skipped: { identical_line: 1 }, joined_earlier: 0 };

export function mergedRow(over: Record<string, unknown> = {}) {
  return {
    id: 7,
    date: "2026-11-05",
    amount_cents: 2257100,
    currency: "VND",
    description: "",
    merchant: "Pho Corner",
    source: "bank",
    direction: "out",
    hints: [] as { column: string; value: string }[],
    status: "pending",
    suggestion: { category: 11, category_name: "Dining out", decision: "shared", preset: "equal", params: {}, basis: "none", rule: null, description: "Pho Corner", times_used: 0 },
    possibly_recorded: null,
    possibly_reimported: null,
    bulk_eligible: false,
    result: null,
    payment: MERGED_PAYMENT,
    ...over,
  };
}

export function reviewBody(rows: ReturnType<typeof mergedRow>[], lastUpload: LastUpload | null = LAST_UPLOAD) {
  return {
    rows,
    counts: { to_review: rows.length, suggested: 0, possibly_added: 0, done: 0, skipped: 0 },
    bulk: { count: 0, totals: [] },
    category_splits: { "11": { preset: "equal", params: {} }, "12": { preset: "equal", params: {} }, "21": { preset: "equal", params: {} } },
    last_upload: lastUpload,
  };
}
