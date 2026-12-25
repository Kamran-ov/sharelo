import { expect, test } from "vitest";

import { ApiError, type BankFormat, type BankPreview, type BankSniff } from "../api";
import {
  addSkipRule,
  cellErrorText,
  chipValues,
  columnDiff,
  editableFormat,
  hintsText,
  mappingBody,
  mappingFromFormat,
  mappingFromSniff,
  mismatchLines,
  missingFields,
  newValueText,
  previewCountsLine,
  removeSkipRule,
  roleOf,
  roleOptions,
  saveBlockers,
  setDirection,
  setSkipColumn,
  skippedLine,
  toggleKeep,
  toggleSkipValue,
  withAmountMode,
  withRole,
  type ColumnRole,
  type MappingState,
  type SaveCheck,
} from "./bankFormats";
import { formatMoney } from "./money";

const col = (name: string, values: string[] = [], distinct = values.length) => ({ name, key: name.toLowerCase().replace(/\s+/g, " "), values, distinct });
const labels = (s: MappingState) => missingFields(s).map((b) => b.label);

const guesses = (over: Partial<BankSniff["guesses"]> = {}): BankSniff["guesses"] => ({
  date_column: null,
  date_format: null,
  amount_mode: null,
  amount_column: null,
  debit_column: null,
  credit_column: null,
  money_out: "negative",
  decimal: null,
  thousands: null,
  description_columns: [],
  merchant_column: null,
  reference_column: null,
  currency_column: null,
  direction_column: null,
  direction_out: [],
  direction_in: [],
  status_column: null,
  status_keep: [],
  hint_columns: [],
  fee_column: null,
  shop_amount_column: null,
  shop_currency_column: null,
  ...over,
});

const WISE_SNIFF: BankSniff = {
  file_type: "csv",
  sheets: [],
  sheet: null,
  encoding: "utf-8",
  delimiter: ",",
  header_row: 1,
  columns: [
    col("ID"),
    col("Status", ["COMPLETED", "CANCELLED", "REFUNDED"]),
    col("Direction", ["OUT", "IN", "NEUTRAL"]),
    col("Created on"),
    col("Source amount (after fees)"),
    col("Source currency"),
    col("Target name"),
    col("Reference"),
    col("Category"),
    col("Note"),
  ],
  guesses: guesses({
    date_column: "Created on",
    date_format: "YYYY-MM-DD HH:MM:SS",
    amount_mode: "direction",
    amount_column: "Source amount (after fees)",
    decimal: ".",
    description_columns: ["Reference"],
    merchant_column: "Target name",
    reference_column: "ID",
    currency_column: "Source currency",
    direction_column: "Direction",
    direction_out: ["OUT"],
    direction_in: ["IN"],
    status_column: "Status",
    status_keep: ["COMPLETED"],
    hint_columns: ["Category", "Note"],
  }),
  lines: [],
  diff: null,
};
const WISE_COLUMNS = WISE_SNIFF.columns.map((c) => c.name);

const INTESA_SNIFF: BankSniff = {
  ...WISE_SNIFF,
  delimiter: ";",
  header_row: 4,
  columns: ["Data contabile", "Data valuta", "Descrizione", "Causale", "Dare", "Avere"].map((n) => col(n)),
  guesses: guesses({
    date_column: "Data contabile",
    date_format: "DD/MM/YYYY",
    amount_mode: "debit_credit",
    debit_column: "Dare",
    credit_column: "Avere",
    decimal: ",",
    thousands: ".",
    description_columns: ["Descrizione", "Causale"],
  }),
};

const preview = (over: Partial<BankPreview> = {}): BankPreview => ({
  header_row: 1,
  columns: WISE_COLUMNS,
  clean: true,
  counts: { out: 10, in: 0, skipped: 8, ignored: 0, errors: 0, identical: 0, payment_groups: 0 },
  skipped: { money_in: 3, "direction:NEUTRAL": 2, "status:CANCELLED": 2, "status:REFUNDED": 1 },
  totals: [{ currency: "EUR", cents: 211815 }],
  file_errors: [],
  rows: [],
  ...over,
});

// ---- guesses and the body ----

test("wise guesses become a direction mapping with OUT out, IN in and NEUTRAL still undecided", () => {
  const s = mappingFromSniff(WISE_SNIFF);
  expect(s.amountMode).toBe("direction");
  expect(s.directions).toEqual({ OUT: "out", IN: "in" });
  expect(missingFields(s)).toEqual([]);
  expect(mappingBody(s)).toEqual({
    file_type: "csv",
    sheet: null,
    encoding: null,
    delimiter: ",",
    date_column: "Created on",
    date_format: "YYYY-MM-DD HH:MM:SS",
    amount: { mode: "direction", column: "Source amount (after fees)", direction_column: "Direction", out: ["OUT"], in: ["IN"], skip: [] },
    decimal: ".",
    thousands: null,
    description_columns: ["Reference"],
    merchant_column: "Target name",
    reference_column: "ID",
    currency_column: "Source currency",
    fee_column: null,
    hint_columns: ["Category", "Note"],
    status: { column: "Status", keep: ["COMPLETED"] },
    money_in: false,
  });
});

test("a Fee column is a role of its own and is sent as fee_column", () => {
  const sniff: BankSniff = { ...WISE_SNIFF, columns: [...WISE_SNIFF.columns, col("Fee")], guesses: guesses({ ...WISE_SNIFF.guesses, fee_column: "Fee" }) };
  const s = mappingFromSniff(sniff);
  expect(roleOf(s, "Fee")).toBe("fee");
  expect(mappingBody(s)!.fee_column).toBe("Fee");
  const names = sniff.columns.map((c) => c.name);
  expect(roleOptions(s, "Note", names).map((o) => o.role)).not.toContain("fee");
  expect(mappingBody(withRole(s, "Fee", "ignore"))!.fee_column).toBeNull();
});

test("choosing Skip for NEUTRAL puts it in the skip list; the body is the shown state", () => {
  const s = setDirection(mappingFromSniff(WISE_SNIFF), "NEUTRAL", "skip");
  const amount = mappingBody(s)!.amount as { skip: string[] };
  expect(amount.skip).toEqual(["NEUTRAL"]);
});

test("a direction column with no money-out value is not ready yet", () => {
  const s = setDirection(mappingFromSniff(WISE_SNIFF), "OUT", "skip");
  expect(labels(s)).toContain("which direction is money out");
  expect(mappingBody(s)).toBeNull();
});

test("a status column needs at least one kept value; toggling a chip adds and removes it", () => {
  let s = toggleKeep(mappingFromSniff(WISE_SNIFF), "COMPLETED");
  expect(s.statusKeep).toEqual([]);
  expect(labels(s)).toContain("which statuses to keep");
  s = toggleKeep(s, "COMPLETED");
  expect(missingFields(s)).toEqual([]);
});

test("intesa guesses keep the debit/credit mode and no 060 extras", () => {
  const body = mappingBody(mappingFromSniff(INTESA_SNIFF))!;
  expect(body.amount).toEqual({ mode: "debit_credit", debit: "Dare", credit: "Avere" });
  expect(body.money_in).toBe(false);
  expect(body.status).toBeNull();
  expect(body.hint_columns).toEqual([]);
});

test("an xlsx mapping names its sheet and sends no encoding or delimiter", () => {
  const sniff: BankSniff = { ...INTESA_SNIFF, file_type: "xlsx", sheets: ["Info", "Movements"], sheet: "Movements", encoding: null, delimiter: null };
  const body = mappingBody(mappingFromSniff(sniff))!;
  expect([body.file_type, body.sheet, body.encoding, body.delimiter]).toEqual(["xlsx", "Movements", null, null]);
});

// ---- one column, one role (KEY vitest of 060 §7) ----

test("one role per column: a used role disappears from the other dropdowns, Ignore and Hint stay", () => {
  const s = mappingFromSniff(WISE_SNIFF);
  const roles = (column: string): ColumnRole[] => roleOptions(s, column, WISE_COLUMNS).map((o) => o.role);
  // "Note" is a hint; "Created on" holds Date, so no other column offers Date.
  expect(roles("Note")).not.toContain("date");
  expect(roles("Created on")).toContain("date");
  expect(roles("Note")).toEqual(expect.arrayContaining(["ignore", "hint"]));
  // Every single role is offered by exactly one column (its holder) or by the free ones.
  for (const role of ["date", "amount", "direction", "merchant", "reference", "currency", "status"] as ColumnRole[]) {
    expect(WISE_COLUMNS.filter((c) => roles(c).includes(role))).toEqual(WISE_COLUMNS.filter((c) => roleOf(s, c) === role));
  }
  // Debit/credit roles do not exist in the direction mode.
  expect(roles("Note")).not.toContain("debit");
});

test("setting a column back to Ignore frees its role for the other columns", () => {
  const s = withRole(mappingFromSniff(WISE_SNIFF), "Target name", "ignore");
  expect(roleOf(s, "Target name")).toBe("ignore");
  expect(roleOptions(s, "Note", WISE_COLUMNS).map((o) => o.role)).toContain("merchant");
});

test("a column taking a role loses its old one; the role's old holder is freed", () => {
  const s = withRole(mappingFromSniff(WISE_SNIFF), "Note", "merchant");
  expect(roleOf(s, "Note")).toBe("merchant");
  expect(roleOf(s, "Target name")).toBe("ignore");
  expect(s.hints).toEqual(["Category"]);
});

test("any number of columns may be hints", () => {
  let s = withRole(mappingFromSniff(WISE_SNIFF), "Target name", "hint");
  s = withRole(s, "Reference", "hint");
  expect(s.hints).toEqual(["Category", "Note", "Target name", "Reference"]);
});

test("changing the amount mode keeps the columns and shows the matching roles", () => {
  const s = withAmountMode(mappingFromSniff(WISE_SNIFF), "signed");
  expect(roleOf(s, "Direction")).toBe("ignore"); // not a role of the signed mode
  expect(roleOf(s, "Source amount (after fees)")).toBe("amount");
  expect(withAmountMode(s, "direction").directionColumn).toBe("Direction");
});

// ---- edit: a new sample against the saved format (vitest of 060 §2 Edit) ----

const SAVED: BankFormat = {
  id: 7,
  name: "Wise",
  file_type: "csv",
  columns: WISE_COLUMNS,
  column_keys: WISE_SNIFF.columns.map((c) => c.key),
  column_count: WISE_COLUMNS.length,
  mapping: { ...mappingBody(setDirection(mappingFromSniff(WISE_SNIFF), "NEUTRAL", "skip"))! },
  imports_count: 1,
  created_at: "2026-12-10T10:00:00Z",
  updated_at: "2026-12-10T10:00:00Z",
  last_used_at: null,
};

test("a new sample shows the new and the missing columns by the server's keys", () => {
  const sample = [...WISE_SNIFF.columns.filter((c) => c.name !== "Status"), col("Fee")];
  expect(columnDiff({ names: SAVED.columns, keys: SAVED.column_keys }, sample)).toEqual({ missing: ["Status"], added: ["Fee"] });
  expect(columnDiff({ names: SAVED.columns, keys: SAVED.column_keys }, WISE_SNIFF.columns)).toEqual({ missing: [], added: [] });
});

test("the saved mapping over a sample without a column leaves that role empty", () => {
  const s = mappingFromFormat(SAVED, WISE_COLUMNS.filter((c) => c !== "Status"));
  expect(s.statusColumn).toBe("");
  expect(s.directions).toEqual({ OUT: "out", IN: "in", NEUTRAL: "skip" });
});

test("chips show the sample's values plus the ones the format already lists", () => {
  expect(chipValues(["OUT", "IN"], ["out", "NEUTRAL"])).toEqual(["OUT", "IN", "NEUTRAL"]);
});

// ---- texts ----

const READY: SaveCheck = { name: "Wise", state: mappingFromSniff(WISE_SNIFF), editing: false, file: true, sniff: "ready", preview: preview(), previewLoading: false, previewFailed: false };
const reasons = (over: Partial<SaveCheck>) => {
  const { blockers, waiting } = saveBlockers({ ...READY, ...over });
  return [...blockers.map((b) => b.label), ...(waiting ? [waiting] : [])];
};
const errors = (n: number) => ({ ...preview().counts, errors: n });

test("test_save_is_disabled_exactly_when_a_blocker_is_listed", () => {
  // Ready: nothing listed, so Save is on.
  expect(reasons({})).toEqual([]);
  expect(reasons({ editing: true, file: false, sniff: "none", preview: undefined })).toEqual([]);
  // Everything else names its reason.
  expect(reasons({ name: " " })).toEqual(["name"]);
  expect(reasons({ name: "", file: false, sniff: "none", state: null, preview: undefined })).toEqual(["name", "sample file"]);
  expect(reasons({ sniff: "loading", state: null })).toEqual(["Reading the file…"]);
  expect(reasons({ sniff: "failed", state: null })).toEqual(["a sample file that can be read"]);
  expect(reasons({ sniff: "no_header" })).toEqual(["the line with the column names"]);
  expect(reasons({ state: { ...READY.state!, dateColumn: "", decimal: "" }, preview: undefined })).toEqual(["date column", "decimal separator"]);
  expect(reasons({ preview: undefined, previewLoading: true })).toEqual(["Checking the preview…"]);
  expect(reasons({ preview: undefined, previewFailed: true })).toEqual(["the preview could not load"]);
  expect(reasons({ preview: preview({ clean: false, counts: errors(3) }) })).toEqual(["3 lines cannot be read"]);
  expect(reasons({ preview: preview({ clean: false, counts: errors(1) }) })).toEqual(["1 line cannot be read"]);
  expect(reasons({ preview: preview({ clean: false, file_errors: [{ code: "reference_not_unique", message: "reference 'X' on lines 2, 5" }] }) })).toEqual(["reference 'X' on lines 2, 5"]);
  // Not clean for a reason nothing above names: still never a silent disabled button.
  expect(reasons({ preview: preview({ clean: false }) })).toEqual(["the preview has problems"]);
});

// ---- 064: skip rows by a column's value ----

test("test_skip_rule_is_sent_without_known_and_only_when_used", () => {
  const plain = mappingFromSniff(WISE_SNIFF);
  expect(mappingBody(plain)).not.toHaveProperty("skip_rules");
  let s = addSkipRule(plain);
  expect(labels(s)).toEqual(["column to skip rows by"]);
  s = setSkipColumn(s, 0, "Status");
  expect(labels(s)).toEqual(["which “Status” values to skip"]);
  s = toggleSkipValue(toggleSkipValue(s, 0, "REFUNDED"), 0, "CANCELLED");
  s = toggleSkipValue(s, 0, "CANCELLED");
  expect(mappingBody(s)!.skip_rules).toEqual([{ column: "Status", values: ["REFUNDED"] }]);
  // Not a role: the column keeps the one it has.
  expect(roleOf(s, "Status")).toBe("status");
  expect(mappingBody(removeSkipRule(s, 0))).not.toHaveProperty("skip_rules");
});

test("test_saved_skip_rules_come_back_and_a_gone_column_drops_its_rule", () => {
  const rules = [{ column: "Status", values: ["REFUNDED"], known: ["COMPLETED", "REFUNDED"] }];
  const format = { mapping: { ...mappingBody(mappingFromSniff(WISE_SNIFF))!, skip_rules: rules }, columns: WISE_COLUMNS } as unknown as BankFormat;
  expect(mappingFromFormat(format, WISE_COLUMNS).skipRules).toEqual(rules);
  expect(mappingFromFormat(format, WISE_COLUMNS.filter((c) => c !== "Status")).skipRules).toEqual([]);
});

test("test_skip_reason_and_new_value_texts", () => {
  expect(skippedLine({ "column:Tipo: Cambio valuta": 2 })).toBe("2 Tipo: Cambio valuta");
  expect(newValueText([{ column: "Tipo", value: "Prelievo" }])).toBe("New value: Tipo = Prelievo");
  expect(newValueText([])).toBeNull();
});

test("the preview line counts payments, money and each skip reason", () => {
  expect(previewCountsLine(preview(), formatMoney)).toBe(
    "10 payments out · 2,118.15 EUR · skipped: 3 money in · 2 NEUTRAL · 2 status CANCELLED · 1 status REFUNDED",
  );
  expect(previewCountsLine(preview({ totals: [{ currency: "", cents: 100 }] }), formatMoney, "EUR (the group’s)")).toContain("1.00 EUR (the group’s)");
  expect(skippedLine({})).toBe("");
});

test("cell errors read in words, the 060 codes included", () => {
  expect(cellErrorText("direction_unknown")).toMatch(/not chosen/);
  expect(cellErrorText("amount_sign_unexpected")).toMatch(/negative/);
  expect(cellErrorText("something_new")).toBe("something new");
});

test("a mismatch says which columns are missing and new, and is never only a title", () => {
  expect(mismatchLines({ format: { id: 1, name: "Wise" }, missing: ["Status"], added: ["Fee"] })).toEqual([
    "This file doesn’t match Wise.",
    "Missing columns: Status",
    "New columns: Fee",
  ]);
  expect(mismatchLines({ format: { id: 1, name: "Wise" }, sheet_missing: true })[1]).toMatch(/sheet/);
  expect(mismatchLines(undefined)).toHaveLength(2);
});

test("only an error that names a format can be edited with the file", () => {
  expect(editableFormat(new ApiError(400, "bank_format_mismatch", "x", { format: { id: 3, name: "Wise" } }))).toEqual({ id: 3, name: "Wise" });
  expect(editableFormat(new ApiError(400, "format_required", "x"))).toBeNull();
  expect(editableFormat(new Error("x"))).toBeNull();
});

test("hints read as column: value", () => {
  expect(hintsText([{ column: "Category", value: "Groceries" }, { column: "Note", value: "x" }])).toBe("Category: Groceries · Note: x");
  expect(hintsText(undefined)).toBe("");
});

// ---- 061: Shop amount / Shop currency and "Merge lines with the same id" ----

test("shop amount and shop currency are roles of their own, sent only when mapped", () => {
  const cols = [...WISE_SNIFF.columns, col("Target amount (after fees)"), col("Target currency")];
  const sniff: BankSniff = { ...WISE_SNIFF, columns: cols, guesses: guesses({ ...WISE_SNIFF.guesses, shop_amount_column: "Target amount (after fees)", shop_currency_column: "Target currency" }) };
  const s = mappingFromSniff(sniff);
  const names = cols.map((c) => c.name);
  expect(roleOf(s, "Target amount (after fees)")).toBe("shop_amount");
  expect(roleOf(s, "Target currency")).toBe("shop_currency");
  // One role per column: a held shop role is not offered to another column.
  expect(roleOptions(s, "Note", names).map((r) => r.role)).not.toContain("shop_amount");
  const body = mappingBody(s)!;
  expect(body.shop_amount_column).toBe("Target amount (after fees)");
  expect(body.shop_currency_column).toBe("Target currency");
  expect("merge_parts" in body).toBe(false); // absent = merge on, as the server stores it
  expect("shop_currency_column" in mappingBody(withRole(s, "Target currency", "ignore"))!).toBe(false);
});

test("merge off is sent as merge_parts false; a new mapping merges", () => {
  expect(mappingBody({ ...mappingFromSniff(WISE_SNIFF), mergeParts: false })!.merge_parts).toBe(false);
  expect(mappingFromSniff(WISE_SNIFF).mergeParts).toBe(true);
});

test("an identical line skip reads in words", () => {
  expect(skippedLine({ identical_line: 1, money_in: 2 })).toBe("1 identical line · 2 money in");
});
