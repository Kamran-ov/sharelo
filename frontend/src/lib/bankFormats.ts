// Ticket 042: the bank-format wizard's pure helpers. The shown mapping is the sent mapping:
// `mappingBody` is the only place a wizard state becomes a request body.
import { ApiError, type BankFormat, type BankMapping, type BankPreview, type BankSniff } from "../api";

export const DATE_FORMATS = ["DD/MM/YYYY", "DD.MM.YYYY", "YYYY-MM-DD", "DD.MM.YY"] as const;
export const DELIMITERS: { value: string; label: string }[] = [
  { value: ",", label: "Comma ," },
  { value: ";", label: "Semicolon ;" },
  { value: "\t", label: "Tab" },
  { value: "|", label: "Bar |" },
];
export const ENCODINGS: { value: string; label: string }[] = [
  { value: "", label: "Automatic" },
  { value: "utf-8", label: "UTF-8" },
  { value: "cp1252", label: "Windows (cp1252)" },
  { value: "latin-1", label: "Latin-1" },
];
export const THOUSANDS: { value: string; label: string }[] = [
  { value: "", label: "None" },
  { value: ".", label: "Dot 1.234" },
  { value: ",", label: "Comma 1,234" },
  { value: " ", label: "Space 1 234" },
  { value: "'", label: "Apostrophe 1'234" },
];

export interface MappingState {
  dateColumn: string;
  dateFormat: string;
  amountMode: "signed" | "debit_credit";
  amountColumn: string;
  moneyOut: "negative" | "positive";
  debitColumn: string;
  creditColumn: string;
  decimal: string;
  thousands: string; // "" = none
  descriptions: [string, string, string]; // "" = unused slot
  merchant: string; // "" = not mapped
  reference: string;
  currency: string;
  encoding: string; // "" = automatic (the decode chain)
  delimiter: string;
}

const pick = (name: string | null | undefined, columns: string[]): string => (name && columns.includes(name) ? name : "");

function slots(names: string[], columns: string[]): [string, string, string] {
  const kept = names.filter((n) => columns.includes(n)).slice(0, 3);
  return [kept[0] ?? "", kept[1] ?? "", kept[2] ?? ""];
}

/** The wizard's starting state from the server's guesses; a field with no guess stays empty. */
export function mappingFromSniff(sniff: BankSniff): MappingState {
  const g = sniff.guesses;
  const cols = sniff.columns;
  return {
    dateColumn: pick(g.date_column, cols),
    dateFormat: g.date_format ?? "",
    amountMode: g.amount_mode === "debit_credit" ? "debit_credit" : "signed",
    amountColumn: pick(g.amount_column, cols),
    moneyOut: g.money_out === "positive" ? "positive" : "negative",
    debitColumn: pick(g.debit_column, cols),
    creditColumn: pick(g.credit_column, cols),
    decimal: g.decimal ?? "",
    thousands: g.thousands ?? "",
    descriptions: slots(g.description_columns, cols),
    merchant: pick(g.merchant_column, cols),
    reference: pick(g.reference_column, cols),
    currency: pick(g.currency_column, cols),
    encoding: "",
    delimiter: sniff.delimiter,
  };
}

/** Edit mode: the stored mapping over this file; a column the file no longer has is left empty. */
export function mappingFromFormat(format: BankFormat, sniff: BankSniff): MappingState {
  const m = format.mapping;
  const cols = sniff.columns;
  const a = m.amount;
  return {
    dateColumn: pick(m.date_column, cols),
    dateFormat: m.date_format,
    amountMode: a.mode === "debit_credit" ? "debit_credit" : "signed",
    amountColumn: pick(a.column, cols),
    moneyOut: a.money_out === "positive" ? "positive" : "negative",
    debitColumn: pick(a.debit, cols),
    creditColumn: pick(a.credit, cols),
    decimal: m.decimal,
    thousands: m.thousands ?? "",
    descriptions: slots(m.description_columns, cols),
    merchant: pick(m.merchant_column, cols),
    reference: pick(m.reference_column, cols),
    currency: pick(m.currency_column, cols),
    encoding: m.encoding ?? "",
    // The file's own delimiter: the format's may be the very thing that changed.
    delimiter: sniff.delimiter,
  };
}

/** What the wizard still needs before it can ask for a preview; [] when complete. */
export function missingFields(s: MappingState): string[] {
  const out: string[] = [];
  if (!s.dateColumn) out.push("date column");
  if (!s.dateFormat) out.push("date format");
  if (s.amountMode === "signed" && !s.amountColumn) out.push("amount column");
  if (s.amountMode === "debit_credit" && !s.debitColumn) out.push("money out column");
  if (s.amountMode === "debit_credit" && !s.creditColumn) out.push("money in column");
  if (!s.decimal) out.push("decimal separator");
  if (!s.descriptions.some(Boolean)) out.push("description column");
  return out;
}

/** The request body for a state, or null while a required field is empty. */
export function mappingBody(s: MappingState): BankMapping | null {
  if (missingFields(s).length) return null;
  const nullable = (v: string) => (v === "" ? null : v);
  return {
    date_column: s.dateColumn,
    date_format: s.dateFormat as BankMapping["date_format"],
    amount:
      s.amountMode === "signed"
        ? { mode: "signed", column: s.amountColumn, money_out: s.moneyOut }
        : { mode: "debit_credit", debit: s.debitColumn, credit: s.creditColumn },
    decimal: s.decimal as BankMapping["decimal"],
    thousands: nullable(s.thousands),
    description_columns: s.descriptions.filter(Boolean),
    merchant_column: nullable(s.merchant),
    reference_column: nullable(s.reference),
    currency_column: nullable(s.currency),
    encoding: nullable(s.encoding),
    delimiter: s.delimiter,
  };
}

/**
 * Save is enabled only for a named format whose preview of the CURRENT mapping is loaded and
 * clean. The server checks again on save (`mapping_preview_errors`); this is the convenience.
 */
export function canSave(name: string, preview: BankPreview | undefined, fetching: boolean): boolean {
  return name.trim() !== "" && preview !== undefined && !fetching && preview.clean;
}

const CELL_TEXT: Record<string, string> = {
  amount_invalid: "not an amount in this format",
  amount_too_many_decimals: "more than two decimals",
  amount_mixed_signs: "this column mixes + and − amounts",
  date_invalid: "not a date in this format",
  currency_invalid: "not a currency code",
  reference_invalid: "missing or too long reference",
};

export function cellErrorText(code: string): string {
  return CELL_TEXT[code] ?? code.replace(/_/g, " ");
}

export interface FormatRef {
  id: number;
  name: string;
}

interface ChangedData {
  format?: FormatRef;
  missing?: string[];
  added?: string[];
  delimiter?: { expected: string; found: string } | null;
  encoding?: { expected: string; found: string } | null;
}

const showDelimiter = (d: string) => (d === "\t" ? "tab" : `"${d}"`);

/** One line for a `bank_format_changed` refusal; never empty for any reason the server sends. */
export function changedText(data: ChangedData | undefined): string {
  const name = data?.format?.name ?? "this bank";
  if (data?.missing?.length) return `${name}: the file has no column ${data.missing.map((c) => `"${c}"`).join(", ")}`;
  if (data?.added?.length) return `${name}: the file has new columns ${data.added.map((c) => `"${c}"`).join(", ")}`;
  if (data?.delimiter) return `${name}: columns are separated by ${showDelimiter(data.delimiter.found)} here, ${showDelimiter(data.delimiter.expected)} in the format`;
  if (data?.encoding) return `${name}: the file is not ${data.encoding.expected} text`;
  return `${name}: the file does not match the saved format`;
}

/** The format an upload error lets the user edit: a changed file, or a recognised file that failed. */
export function editableFormat(e: unknown): FormatRef | null {
  if (!(e instanceof ApiError) || !e.data) return null;
  const f = (e.data as { format?: unknown }).format;
  if (f && typeof f === "object" && typeof (f as FormatRef).id === "number" && typeof (f as FormatRef).name === "string") return f as FormatRef;
  return null;
}

/** "5 payments out · 2,132.26 EUR · 2 other lines skipped". */
export function previewCountsLine(p: BankPreview, format: (cents: number) => string): string {
  const out = `${p.counts.out} payment${p.counts.out === 1 ? "" : "s"} out`;
  const money = p.totals.map((t) => `${format(t.cents)} ${t.currency}`).join(" + ");
  const skipped = p.counts.in_or_ignored ? ` · ${p.counts.in_or_ignored} other line${p.counts.in_or_ignored === 1 ? "" : "s"} skipped` : "";
  const errors = p.counts.errors ? ` · ${p.counts.errors} line${p.counts.errors === 1 ? "" : "s"} with errors` : "";
  return `${out}${money ? ` · ${money}` : ""}${skipped}${errors}`;
}

/** A stable key for one picked file, for query keys. */
export const fileKey = (f: File) => `${f.name}:${f.size}:${f.lastModified}`;

// ---- 053: the desktop wizard maps from a role dropdown above each file column ----

export type ColumnRole = "ignore" | "date" | "amount" | "debit" | "credit" | "description1" | "description2" | "description3" | "merchant" | "reference" | "currency";

export const COLUMN_ROLES: { role: ColumnRole; label: string }[] = [
  { role: "ignore", label: "Ignore" },
  { role: "date", label: "Date" },
  { role: "amount", label: "Amount" },
  { role: "debit", label: "Money out (debit)" },
  { role: "credit", label: "Money in (credit)" },
  { role: "description1", label: "Description 1" },
  { role: "description2", label: "Description 2" },
  { role: "description3", label: "Description 3" },
  { role: "merchant", label: "Shop" },
  { role: "reference", label: "Reference" },
  { role: "currency", label: "Currency" },
];

/** The role a file column holds in a state; a field of the inactive amount mode does not count. */
export function roleOf(s: MappingState, column: string): ColumnRole {
  if (!column) return "ignore";
  if (s.dateColumn === column) return "date";
  if (s.amountMode === "signed" && s.amountColumn === column) return "amount";
  if (s.amountMode === "debit_credit" && s.debitColumn === column) return "debit";
  if (s.amountMode === "debit_credit" && s.creditColumn === column) return "credit";
  const slot = s.descriptions.indexOf(column);
  if (slot >= 0) return `description${slot + 1}` as ColumnRole;
  if (s.merchant === column) return "merchant";
  if (s.reference === column) return "reference";
  if (s.currency === column) return "currency";
  return "ignore";
}

/**
 * `column` takes `role`; a role is held by one column only, so the column that held it is freed,
 * and the column loses whatever role it had. Debit or Credit switch to "money out and money in
 * columns", Amount back to "one column with + and −".
 */
export function withRole(s: MappingState, column: string, role: ColumnRole): MappingState {
  const free = (v: string) => (v === column ? "" : v);
  const next: MappingState = {
    ...s,
    dateColumn: free(s.dateColumn),
    amountColumn: free(s.amountColumn),
    debitColumn: free(s.debitColumn),
    creditColumn: free(s.creditColumn),
    descriptions: s.descriptions.map(free) as MappingState["descriptions"],
    merchant: free(s.merchant),
    reference: free(s.reference),
    currency: free(s.currency),
  };
  switch (role) {
    case "ignore":
      return next;
    case "date":
      return { ...next, dateColumn: column };
    case "amount":
      return { ...next, amountColumn: column, amountMode: "signed" };
    case "debit":
      return { ...next, debitColumn: column, amountMode: "debit_credit" };
    case "credit":
      return { ...next, creditColumn: column, amountMode: "debit_credit" };
    case "merchant":
      return { ...next, merchant: column };
    case "reference":
      return { ...next, reference: column };
    case "currency":
      return { ...next, currency: column };
    default: {
      const slot = Number(role.slice("description".length)) - 1;
      const descriptions = [...next.descriptions] as MappingState["descriptions"];
      descriptions[slot] = column;
      return { ...next, descriptions };
    }
  }
}
