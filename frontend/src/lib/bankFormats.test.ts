import { expect, test } from "vitest";

import { ApiError, type BankFormat, type BankPreview, type BankSniff } from "../api";
import { canSave, cellErrorText, changedText, COLUMN_ROLES, editableFormat, mappingBody, mappingFromFormat, mappingFromSniff, missingFields, previewCountsLine, roleOf, withRole } from "./bankFormats";
import { formatMoney } from "./money";

const INTESA_SNIFF: BankSniff = {
  encoding: "utf-8",
  delimiter: ";",
  header_row: 4,
  columns: ["Data contabile", "Data valuta", "Descrizione", "Causale", "Dare", "Avere"],
  guesses: {
    date_column: "Data contabile",
    date_format: "DD/MM/YYYY",
    amount_mode: "debit_credit",
    amount_column: null,
    debit_column: "Dare",
    credit_column: "Avere",
    money_out: "negative",
    decimal: ",",
    thousands: ".",
    description_columns: ["Descrizione", "Causale"],
    merchant_column: null,
    reference_column: null,
    currency_column: null,
  },
  lines: [],
};

const ENGLISH_SNIFF: BankSniff = {
  ...INTESA_SNIFF,
  delimiter: ",",
  header_row: 1,
  columns: ["Date", "Description", "Merchant", "Amount", "Currency", "Reference"],
  guesses: {
    date_column: "Date",
    date_format: "YYYY-MM-DD",
    amount_mode: "signed",
    amount_column: "Amount",
    debit_column: null,
    credit_column: null,
    money_out: "negative",
    decimal: ".",
    thousands: ",",
    description_columns: ["Description"],
    merchant_column: "Merchant",
    reference_column: "Reference",
    currency_column: "Currency",
  },
};

const preview = (over: Partial<BankPreview> = {}): BankPreview => ({
  header_row: 4,
  columns: INTESA_SNIFF.columns,
  clean: true,
  counts: { out: 5, in_or_ignored: 2, errors: 0 },
  totals: [{ currency: "EUR", cents: 213226 }],
  file_errors: [],
  rows: [],
  ...over,
});

test("test_save_is_disabled_while_any_preview_cell_has_an_error", () => {
  // KEY pair on the client: an unclean preview disables Save, the fixed mapping's clean one enables it.
  expect(canSave("Intesa", preview({ clean: false, counts: { out: 4, in_or_ignored: 2, errors: 1 } }), false)).toBe(false);
  expect(canSave("Intesa", preview(), false)).toBe(true);
});

test("test_save_is_disabled_while_the_preview_is_loading_or_the_name_is_blank", () => {
  expect(canSave("Intesa", undefined, true)).toBe(false);
  expect(canSave("Intesa", preview(), true)).toBe(false);
  expect(canSave("   ", preview(), false)).toBe(false);
});

test("test_debit_credit_guesses_become_the_sent_mapping", () => {
  const state = mappingFromSniff(INTESA_SNIFF);
  expect(mappingBody(state)).toEqual({
    date_column: "Data contabile",
    date_format: "DD/MM/YYYY",
    amount: { mode: "debit_credit", debit: "Dare", credit: "Avere" },
    decimal: ",",
    thousands: ".",
    description_columns: ["Descrizione", "Causale"],
    merchant_column: null,
    reference_column: null,
    currency_column: null,
    encoding: null,
    delimiter: ";",
  });
});

test("test_signed_guesses_become_the_sent_mapping", () => {
  expect(mappingBody(mappingFromSniff(ENGLISH_SNIFF))).toEqual({
    date_column: "Date",
    date_format: "YYYY-MM-DD",
    amount: { mode: "signed", column: "Amount", money_out: "negative" },
    decimal: ".",
    thousands: ",",
    description_columns: ["Description"],
    merchant_column: "Merchant",
    reference_column: "Reference",
    currency_column: "Currency",
    encoding: null,
    delimiter: ",",
  });
});

test("test_an_incomplete_mapping_sends_nothing_and_names_what_is_missing", () => {
  const state = { ...mappingFromSniff(INTESA_SNIFF), debitColumn: "", decimal: "" };
  expect(mappingBody(state)).toBeNull();
  expect(missingFields(state)).toEqual(["money out column", "decimal separator"]);
});

test("test_edit_mode_keeps_present_columns_and_empties_a_missing_one", () => {
  const format = {
    id: 3,
    name: "Intesa",
    columns: INTESA_SNIFF.columns,
    created_by_name: "Ann",
    created_at: "",
    updated_at: "",
    last_used_at: null,
    mapping: { ...mappingBody(mappingFromSniff(INTESA_SNIFF))!, encoding: "cp1252", delimiter: "," },
  } as BankFormat;
  const renamed = { ...INTESA_SNIFF, columns: INTESA_SNIFF.columns.map((c) => (c === "Dare" ? "Addebito" : c)) };
  const state = mappingFromFormat(format, renamed);
  expect(state.debitColumn).toBe("");
  expect(state.creditColumn).toBe("Avere");
  expect(state.encoding).toBe("cp1252");
  expect(state.delimiter).toBe(";"); // the file's own delimiter
});

test("test_changed_text_is_never_empty", () => {
  const format = { id: 1, name: "Intesa" };
  expect(changedText({ format, missing: ["Dare"], added: ["Addebito"] })).toBe('Intesa: the file has no column "Dare"');
  expect(changedText({ format, missing: [], added: ["Note"] })).toBe('Intesa: the file has new columns "Note"');
  expect(changedText({ format, missing: [], added: [], delimiter: { expected: ",", found: ";" } })).toBe('Intesa: columns are separated by ";" here, "," in the format');
  expect(changedText({ format, missing: [], added: [], encoding: { expected: "utf-8", found: "cp1252" } })).toBe("Intesa: the file is not utf-8 text");
  expect(changedText(undefined)).not.toBe("");
});

test("test_edit_format_link_appears_for_a_changed_or_failing_recognised_file", () => {
  const format = { id: 7, name: "Intesa" };
  expect(editableFormat(new ApiError(400, "bank_format_changed", "x", { format, missing: ["Dare"] }))).toEqual(format);
  expect(editableFormat(new ApiError(400, "bad_bank_row", "line 5", { format }))).toEqual(format);
  expect(editableFormat(new ApiError(400, "bad_bank_row", "line 5"))).toBeNull();
  expect(editableFormat(new ApiError(400, "unknown_bank_format", "x"))).toBeNull();
  expect(editableFormat(new Error("boom"))).toBeNull();
});

test("test_cell_error_codes_read_as_words", () => {
  expect(cellErrorText("amount_invalid")).toBe("not an amount in this format");
  expect(cellErrorText("date_invalid")).toBe("not a date in this format");
  expect(cellErrorText("something_new")).toBe("something new");
});

test("test_preview_counts_line", () => {
  expect(previewCountsLine(preview(), formatMoney)).toBe("5 payments out · 2,132.26 EUR · 2 other lines skipped");
  expect(previewCountsLine(preview({ counts: { out: 1, in_or_ignored: 0, errors: 1 }, totals: [{ currency: "EUR", cents: 120 }] }), formatMoney)).toBe(
    "1 payment out · 1.20 EUR · 1 line with errors",
  );
});

// ---- 053: role dropdowns above each column ----

test("test_role_of_and_with_role_round_trip", () => {
  const start = mappingFromSniff(ENGLISH_SNIFF);
  expect(ENGLISH_SNIFF.columns.map((c) => roleOf(start, c))).toEqual(["date", "description1", "merchant", "amount", "currency", "reference"]);
  for (const { role } of COLUMN_ROLES) {
    const next = withRole(start, "Reference", role);
    expect(roleOf(next, "Reference")).toBe(role);
  }
  // Re-applying every column's own role changes nothing that is sent.
  const same = ENGLISH_SNIFF.columns.reduce((s, c) => withRole(s, c, roleOf(start, c)), start);
  expect(mappingBody(same)).toEqual(mappingBody(start));
  // Ignore frees the column: the description slot empties and the body says what is missing.
  const ignored = withRole(start, "Description", "ignore");
  expect(roleOf(ignored, "Description")).toBe("ignore");
  expect(mappingBody(ignored)).toBeNull();
  expect(missingFields(ignored)).toEqual(["description column"]);
});

test("test_picking_a_held_role_frees_the_other_column", () => {
  const start = mappingFromSniff(INTESA_SNIFF);
  expect(roleOf(start, "Data contabile")).toBe("date");
  const next = withRole(start, "Data valuta", "date");
  expect(roleOf(next, "Data valuta")).toBe("date");
  expect(roleOf(next, "Data contabile")).toBe("ignore");
  expect(INTESA_SNIFF.columns.filter((c) => roleOf(next, c) === "date")).toEqual(["Data valuta"]);
  // A column changing role leaves its old one: Causale was Description 2.
  const moved = withRole(start, "Causale", "merchant");
  expect(moved.descriptions).toEqual(["Descrizione", "", ""]);
  expect(mappingBody(moved)?.merchant_column).toBe("Causale");
});

test("test_debit_or_credit_switches_amount_mode", () => {
  const signed = mappingFromSniff(ENGLISH_SNIFF);
  expect(signed.amountMode).toBe("signed");
  const debit = withRole(signed, "Amount", "debit");
  expect(debit.amountMode).toBe("debit_credit");
  expect(roleOf(debit, "Amount")).toBe("debit");
  const both = withRole(debit, "Reference", "credit");
  expect(mappingBody(both)?.amount).toEqual({ mode: "debit_credit", debit: "Amount", credit: "Reference" });
  const back = withRole(both, "Amount", "amount");
  expect(back.amountMode).toBe("signed");
  expect(mappingBody(back)?.amount).toEqual({ mode: "signed", column: "Amount", money_out: "negative" });
  // The credit column no longer holds a role once the mode is signed again.
  expect(roleOf(back, "Reference")).toBe("ignore");
});
