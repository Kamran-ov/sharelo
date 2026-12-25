// Tickets 042/060: the bank-format editor's pure helpers. The shown mapping is the sent mapping:
// `mappingBody` is the only place an editor state becomes a request body. No business rule
// lives here: the server reads every line (`/bank-formats/preview`) and decides.
import { ApiError, type BankFormat, type BankMapping, type BankPreview, type BankSniff } from "../api";

export const DATE_FORMATS = ["DD/MM/YYYY", "DD.MM.YYYY", "DD-MM-YYYY", "YYYY-MM-DD", "DD.MM.YY", "YYYY-MM-DD HH:MM:SS"] as const;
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

export type AmountMode = "signed" | "direction" | "debit_credit";
export const AMOUNT_MODES: { mode: AmountMode; label: string; hint: string }[] = [
  { mode: "signed", label: "One amount column", hint: "Money out and in in one column, told apart by + and −" },
  { mode: "direction", label: "Amount + direction column", hint: "Amounts are positive; another column says OUT or IN" },
  { mode: "debit_credit", label: "Money out and Money in columns", hint: "Two columns, one of them filled on each line" },
];

/** What one direction value means. "" = not decided yet (the preview then shows the line as an error). */
export type DirectionChoice = "out" | "in" | "skip" | "";

export interface SkipRuleState {
  column: string; // "" = not picked yet
  values: string[];
  /** The values the saved format knows; the chips when no sample is loaded. */
  known: string[];
}

/** A skip column holds a small set of kinds; the server refuses more. */
export const MAX_SKIP_VALUES = 30;

export interface MappingState {
  fileType: "csv" | "xlsx";
  sheet: string;
  dateColumn: string;
  dateFormat: string;
  amountMode: AmountMode;
  amountColumn: string;
  moneyOut: "negative" | "positive";
  directionColumn: string;
  /** Direction value as written → what it means. */
  directions: Record<string, DirectionChoice>;
  debitColumn: string;
  creditColumn: string;
  decimal: string;
  thousands: string; // "" = none
  descriptions: [string, string, string]; // "" = unused slot
  merchant: string; // "" = not mapped
  reference: string; // the bank row id
  currency: string;
  /** A fee added to what left the account (Revolut "Fee"); "" = none. */
  fee: string;
  /** 061: what the shop got (Wise "Target amount" / "Target currency"); "" = not mapped. */
  shopAmount: string;
  shopCurrency: string;
  /** 061: lines with the same bank row id become one payment in review. */
  mergeParts: boolean;
  statusColumn: string;
  statusKeep: string[];
  hints: string[];
  moneyIn: boolean;
  /** 064: skip the rows whose column holds one of these values. */
  skipRules: SkipRuleState[];
  encoding: string; // "" = automatic (the decode chain)
  delimiter: string;
}

const pick = (name: string | null | undefined, columns: string[]): string => (name && columns.includes(name) ? name : "");

function slots(names: string[], columns: string[]): [string, string, string] {
  const kept = names.filter((n) => columns.includes(n)).slice(0, 3);
  return [kept[0] ?? "", kept[1] ?? "", kept[2] ?? ""];
}

export const sniffNames = (sniff: BankSniff): string[] => sniff.columns.map((c) => c.name);

/** The editor's starting state from the server's guesses; a field with no guess stays empty. */
export function mappingFromSniff(sniff: BankSniff): MappingState {
  const g = sniff.guesses;
  const cols = sniffNames(sniff);
  const directions: Record<string, DirectionChoice> = {};
  for (const v of g.direction_out) directions[v] = "out";
  for (const v of g.direction_in) directions[v] = "in";
  const mode: AmountMode = g.amount_mode === "debit_credit" ? "debit_credit" : g.amount_mode === "direction" ? "direction" : "signed";
  return {
    fileType: sniff.file_type,
    sheet: sniff.sheet ?? "",
    dateColumn: pick(g.date_column, cols),
    dateFormat: g.date_format ?? "",
    amountMode: mode,
    amountColumn: pick(g.amount_column, cols),
    moneyOut: g.money_out === "positive" ? "positive" : "negative",
    directionColumn: pick(g.direction_column, cols),
    directions,
    debitColumn: pick(g.debit_column, cols),
    creditColumn: pick(g.credit_column, cols),
    decimal: g.decimal ?? "",
    thousands: g.thousands ?? "",
    descriptions: slots(g.description_columns, cols),
    merchant: pick(g.merchant_column, cols),
    reference: pick(g.reference_column, cols),
    currency: pick(g.currency_column, cols),
    fee: pick(g.fee_column, cols),
    shopAmount: pick(g.shop_amount_column, cols),
    shopCurrency: pick(g.shop_currency_column, cols),
    mergeParts: true,
    statusColumn: pick(g.status_column, cols),
    statusKeep: [...g.status_keep],
    hints: g.hint_columns.filter((h) => cols.includes(h)),
    moneyIn: false,
    skipRules: [],
    encoding: "",
    delimiter: sniff.delimiter ?? "",
  };
}

/** The stored mapping over `columns` (a new sample's, or the format's own); a column the file no longer has is left empty. */
export function mappingFromFormat(format: BankFormat, columns: string[], fileType?: "csv" | "xlsx", sheet?: string | null, delimiter?: string | null): MappingState {
  const m = format.mapping;
  const a = m.amount;
  const directions: Record<string, DirectionChoice> = {};
  for (const v of a.out ?? []) directions[v] = "out";
  for (const v of (a as { in?: string[] }).in ?? []) directions[v] = "in";
  for (const v of a.skip ?? []) directions[v] = "skip";
  return {
    fileType: fileType ?? m.file_type,
    sheet: sheet ?? m.sheet ?? "",
    dateColumn: pick(m.date_column, columns),
    dateFormat: m.date_format,
    amountMode: a.mode,
    amountColumn: pick(a.column, columns),
    moneyOut: a.money_out === "positive" ? "positive" : "negative",
    directionColumn: pick(a.direction_column, columns),
    directions,
    debitColumn: pick(a.debit, columns),
    creditColumn: pick(a.credit, columns),
    decimal: m.decimal,
    thousands: m.thousands ?? "",
    descriptions: slots(m.description_columns, columns),
    merchant: pick(m.merchant_column, columns),
    reference: pick(m.reference_column, columns),
    currency: pick(m.currency_column, columns),
    fee: pick(m.fee_column, columns),
    shopAmount: pick(m.shop_amount_column, columns),
    shopCurrency: pick(m.shop_currency_column, columns),
    mergeParts: m.merge_parts ?? true,
    statusColumn: pick(m.status?.column, columns),
    statusKeep: [...(m.status?.keep ?? [])],
    hints: m.hint_columns.filter((h) => columns.includes(h)),
    moneyIn: m.money_in,
    skipRules: (m.skip_rules ?? []).filter((r) => columns.includes(r.column)).map((r) => ({ column: r.column, values: [...r.values], known: [...(r.known ?? [])] })),
    encoding: m.encoding ?? "",
    // A new sample's own delimiter: the format's may be the very thing that changed.
    delimiter: delimiter ?? m.delimiter ?? "",
  };
}

/** One reason Save is off, and the `data-field` of the place to fix it (064). */
export interface SaveBlocker {
  field: string;
  label: string;
}

/** What the editor still needs before it can ask for a preview; [] when complete. */
export function missingFields(s: MappingState): SaveBlocker[] {
  const out: SaveBlocker[] = [];
  const need = (missing: boolean, field: string, label: string) => {
    if (missing) out.push({ field, label });
  };
  need(!s.dateColumn, "columns", "date column");
  need(!s.dateFormat, "date-format", "date format");
  need(s.amountMode !== "debit_credit" && !s.amountColumn, "columns", "amount column");
  need(s.amountMode === "direction" && !s.directionColumn, "columns", "direction column");
  need(s.amountMode === "direction" && !!s.directionColumn && !Object.values(s.directions).includes("out"), "directions", "which direction is money out");
  need(s.amountMode === "debit_credit" && !s.debitColumn, "columns", "money out column");
  need(s.amountMode === "debit_credit" && !s.creditColumn, "columns", "money in column");
  need(!s.decimal, "decimal", "decimal separator");
  need(!s.descriptions.some(Boolean), "columns", "description column");
  need(!!s.statusColumn && s.statusKeep.length === 0, "statuses", "which statuses to keep");
  need(s.fileType === "csv" && !s.delimiter, "separator", "separator");
  s.skipRules.forEach((r, i) => {
    need(!r.column, `skip-${i}`, "column to skip rows by");
    need(!!r.column && r.values.length === 0, `skip-${i}`, `which “${r.column}” values to skip`);
  });
  return out;
}

export interface SaveCheck {
  name: string;
  state: MappingState | null;
  editing: boolean;
  file: boolean;
  /** The sample's reading: still running, failed, or its column names not found. */
  sniff: "none" | "loading" | "failed" | "no_header" | "ready";
  preview: BankPreview | undefined;
  previewLoading: boolean;
  previewFailed: boolean;
}

/**
 * Everything that keeps Save off, each with the place to fix it, plus what is still being checked.
 * Save is on exactly when both are empty, so a disabled Save always says why (064).
 */
export function saveBlockers(c: SaveCheck): { blockers: SaveBlocker[]; waiting: string | null } {
  const blockers: SaveBlocker[] = [];
  if (!c.name.trim()) blockers.push({ field: "name", label: "name" });
  if (!c.file && !c.editing) blockers.push({ field: "sample", label: "sample file" });
  if (c.file && c.sniff === "loading") return { blockers, waiting: "Reading the file…" };
  if (c.file && c.sniff === "failed") return { blockers: [...blockers, { field: "sample", label: "a sample file that can be read" }], waiting: null };
  if (c.file && c.sniff === "no_header") return { blockers: [...blockers, { field: "header", label: "the line with the column names" }], waiting: null };
  if (!c.state) return { blockers, waiting: null };
  const missing = missingFields(c.state);
  blockers.push(...missing);
  if (!c.file || missing.length) return { blockers, waiting: null };
  if (c.previewLoading) return { blockers, waiting: "Checking the preview…" };
  if (c.previewFailed || !c.preview) return { blockers: [...blockers, { field: "preview", label: "the preview could not load" }], waiting: null };
  const errors = c.preview.counts.errors;
  if (errors > 0) blockers.push({ field: "preview", label: `${errors} line${errors === 1 ? "" : "s"} cannot be read` });
  for (const f of c.preview.file_errors) blockers.push({ field: "preview", label: f.message });
  // Never a silent "off": the server says not clean for a reason this list does not know.
  if (!c.preview.clean && !blockers.some((b) => b.field === "preview")) blockers.push({ field: "preview", label: "the preview has problems" });
  return { blockers, waiting: null };
}

const listed = (s: MappingState, choice: DirectionChoice) =>
  Object.entries(s.directions)
    .filter(([, c]) => c === choice)
    .map(([v]) => v);

/** The request body for a state, or null while a required field is empty. */
export function mappingBody(s: MappingState): BankMapping | null {
  if (missingFields(s).length) return null;
  const nullable = (v: string) => (v === "" ? null : v);
  let amount: BankMapping["amount"];
  if (s.amountMode === "signed") amount = { mode: "signed", column: s.amountColumn, money_out: s.moneyOut };
  else if (s.amountMode === "direction")
    amount = { mode: "direction", column: s.amountColumn, direction_column: s.directionColumn, out: listed(s, "out"), in: listed(s, "in"), skip: listed(s, "skip") } as BankMapping["amount"];
  else amount = { mode: "debit_credit", debit: s.debitColumn, credit: s.creditColumn };
  const csv = s.fileType === "csv";
  return {
    file_type: s.fileType,
    sheet: csv ? null : s.sheet,
    encoding: csv ? nullable(s.encoding) : null,
    delimiter: csv ? s.delimiter : null,
    date_column: s.dateColumn,
    date_format: s.dateFormat as BankMapping["date_format"],
    amount,
    decimal: s.decimal as BankMapping["decimal"],
    thousands: nullable(s.thousands),
    description_columns: s.descriptions.filter(Boolean),
    merchant_column: nullable(s.merchant),
    reference_column: nullable(s.reference),
    currency_column: nullable(s.currency),
    fee_column: nullable(s.fee),
    hint_columns: [...s.hints],
    status: s.statusColumn ? { column: s.statusColumn, keep: [...s.statusKeep] } : null,
    money_in: s.moneyIn,
    // 061: sent only when used, as the server stores them (absent = not mapped / merge on).
    ...(s.shopAmount ? { shop_amount_column: s.shopAmount } : {}),
    ...(s.shopCurrency ? { shop_currency_column: s.shopCurrency } : {}),
    ...(s.mergeParts ? {} : { merge_parts: false }),
    // 064: `known` is the server's own and never sent.
    ...(s.skipRules.length ? { skip_rules: s.skipRules.map((r) => ({ column: r.column, values: [...r.values] })) } : {}),
  };
}

const CELL_TEXT: Record<string, string> = {
  amount_invalid: "not an amount in this format",
  amount_too_many_decimals: "more than two decimals",
  amount_mixed_signs: "this column mixes + and − amounts",
  amount_sign_unexpected: "a negative amount, but the direction column says which way money went",
  date_invalid: "not a date in this format",
  currency_invalid: "not a currency code",
  reference_invalid: "missing or too long bank row id",
  direction_unknown: "a direction value not chosen as Out, In or Skip",
};

export function cellErrorText(code: string): string {
  return CELL_TEXT[code] ?? code.replace(/_/g, " ");
}

/** "money_in" → "money in"; "status:CANCELLED" → "status CANCELLED"; "direction:NEUTRAL" → "NEUTRAL". */
export function skipReasonText(reason: string): string {
  if (reason === "money_in") return "money in";
  if (reason === "zero") return "zero amount";
  if (reason.startsWith("status:")) return `status ${reason.slice("status:".length)}`;
  if (reason.startsWith("direction:")) return reason.slice("direction:".length);
  // 061: a line repeating an earlier one with the same bank row id, every mapped cell equal.
  if (reason === "identical_line") return "identical line";
  // 064: "column:Tipo: Cambio valuta".
  if (reason.startsWith("column:")) return reason.slice("column:".length);
  return reason;
}

/** "3 money in · 2 status CANCELLED · 1 NEUTRAL"; "" when nothing was skipped. */
export function skippedLine(skipped: Record<string, number>): string {
  return Object.entries(skipped)
    .filter(([, n]) => n > 0)
    .map(([reason, n]) => `${n} ${skipReasonText(reason)}`)
    .join(" · ");
}

export interface FormatRef {
  id: number;
  name: string;
}

/** The format an upload error lets the person edit with the file they chose. */
export function editableFormat(e: unknown): FormatRef | null {
  if (!(e instanceof ApiError) || !e.data) return null;
  const f = (e.data as { format?: unknown }).format;
  if (f && typeof f === "object" && typeof (f as FormatRef).id === "number" && typeof (f as FormatRef).name === "string") return f as FormatRef;
  return null;
}

export interface MismatchData {
  format?: FormatRef;
  missing?: string[];
  added?: string[];
  sheet_missing?: boolean;
}

/** The lines a `bank_format_mismatch` shows: never empty for anything the server sends. */
export function mismatchLines(data: MismatchData | undefined): string[] {
  const name = data?.format?.name ?? "the format";
  const out = [`This file doesn’t match ${name}.`];
  if (data?.sheet_missing) out.push("The sheet the format reads is not in this file.");
  if (data?.missing?.length) out.push(`Missing columns: ${data.missing.join(", ")}`);
  if (data?.added?.length) out.push(`New columns: ${data.added.join(", ")}`);
  if (out.length === 1) out.push("Its column names were not found.");
  return out;
}

/** "10 payments out · 2,132.26 EUR · 3 money in · 2 status CANCELLED · 1 line with errors". */
export function previewCountsLine(p: BankPreview, format: (cents: number) => string, groupCurrency = "the group’s currency"): string {
  const out = `${p.counts.out} payment${p.counts.out === 1 ? "" : "s"} out`;
  const money = p.totals.map((t) => `${format(t.cents)} ${t.currency || groupCurrency}`).join(" + ");
  const ins = p.counts.in ? ` · ${p.counts.in} money in to review` : "";
  const skipped = skippedLine(p.skipped);
  const errors = p.counts.errors ? ` · ${p.counts.errors} line${p.counts.errors === 1 ? "" : "s"} with errors` : "";
  return `${out}${money ? ` · ${money}` : ""}${ins}${skipped ? ` · skipped: ${skipped}` : ""}${errors}`;
}

/** A stable key for one picked file, for query keys. */
export const fileKey = (f: File) => `${f.name}:${f.size}:${f.lastModified}`;

/**
 * 060: a new sample against the saved format, by the server's normalised keys only (no header
 * normalisation in TypeScript). `missing` = saved columns the sample lacks; `added` = new ones.
 */
export function columnDiff(saved: { names: string[]; keys: string[] }, sample: { name: string; key: string }[]): { missing: string[]; added: string[] } {
  const sampleKeys = new Set(sample.map((c) => c.key));
  const savedKeys = new Set(saved.keys);
  return {
    missing: saved.names.filter((_, i) => !sampleKeys.has(saved.keys[i])),
    added: sample.filter((c) => !savedKeys.has(c.key)).map((c) => c.name),
  };
}

// ---- One column, one role (060 §7): a dropdown above (desktop) or on (phone) each column ----

export type ColumnRole =
  | "ignore"
  | "date"
  | "amount"
  | "direction"
  | "debit"
  | "credit"
  | "description1"
  | "description2"
  | "description3"
  | "merchant"
  | "reference"
  | "currency"
  | "fee"
  | "shop_amount"
  | "shop_currency"
  | "status"
  | "hint";

export const COLUMN_ROLES: { role: ColumnRole; label: string }[] = [
  { role: "ignore", label: "Ignore" },
  { role: "date", label: "Date" },
  { role: "amount", label: "Amount" },
  { role: "direction", label: "Direction" },
  { role: "debit", label: "Money out" },
  { role: "credit", label: "Money in" },
  { role: "description1", label: "Description" },
  { role: "description2", label: "Description, part 2" },
  { role: "description3", label: "Description, part 3" },
  { role: "merchant", label: "Shop / merchant" },
  { role: "reference", label: "Bank row id" },
  { role: "currency", label: "Currency" },
  { role: "fee", label: "Fee (added to the amount)" },
  { role: "shop_amount", label: "Shop amount" },
  { role: "shop_currency", label: "Shop currency" },
  { role: "status", label: "Status" },
  { role: "hint", label: "Hint (shown in review)" },
];

/** 061: why the two shop roles exist, shown under the role list in the editor. */
export const SHOP_ROLES_HELP =
  "Shop amount and Shop currency (Wise: Target amount / Target currency) are used to merge a payment paid from several balances into one, in the shop's currency.";

/** Roles any number of columns may hold at once. */
const MANY: ReadonlySet<ColumnRole> = new Set(["ignore", "hint"]);

/** Roles that exist in an amount mode; the others are hidden for it. */
function inMode(role: ColumnRole, mode: AmountMode): boolean {
  if (role === "amount") return mode !== "debit_credit";
  if (role === "direction") return mode === "direction";
  if (role === "debit" || role === "credit") return mode === "debit_credit";
  return true;
}

/** The role a file column holds in a state; a field of the inactive amount mode does not count. */
export function roleOf(s: MappingState, column: string): ColumnRole {
  if (!column) return "ignore";
  if (s.dateColumn === column) return "date";
  if (s.amountMode !== "debit_credit" && s.amountColumn === column) return "amount";
  if (s.amountMode === "direction" && s.directionColumn === column) return "direction";
  if (s.amountMode === "debit_credit" && s.debitColumn === column) return "debit";
  if (s.amountMode === "debit_credit" && s.creditColumn === column) return "credit";
  const slot = s.descriptions.indexOf(column);
  if (slot >= 0) return `description${slot + 1}` as ColumnRole;
  if (s.merchant === column) return "merchant";
  if (s.reference === column) return "reference";
  if (s.currency === column) return "currency";
  if (s.fee === column) return "fee";
  if (s.shopAmount === column) return "shop_amount";
  if (s.shopCurrency === column) return "shop_currency";
  if (s.statusColumn === column) return "status";
  if (s.hints.includes(column)) return "hint";
  return "ignore";
}

/**
 * The roles `column`'s dropdown offers: its own, Ignore and Hint always, and every other role of
 * the current amount mode that no other column holds. A role in use elsewhere disappears; setting
 * that column back to Ignore brings it back.
 */
export function roleOptions(s: MappingState, column: string, columns: string[]): { role: ColumnRole; label: string }[] {
  const own = roleOf(s, column);
  const taken = new Set(columns.filter((c) => c !== column).map((c) => roleOf(s, c)));
  return COLUMN_ROLES.filter(({ role }) => role === own || MANY.has(role) || (inMode(role, s.amountMode) && !taken.has(role)));
}

/** `column` takes `role`; the column loses whatever role it had (a single role is held by one column only). */
export function withRole(s: MappingState, column: string, role: ColumnRole): MappingState {
  const free = (v: string) => (v === column ? "" : v);
  const next: MappingState = {
    ...s,
    dateColumn: free(s.dateColumn),
    amountColumn: free(s.amountColumn),
    directionColumn: free(s.directionColumn),
    debitColumn: free(s.debitColumn),
    creditColumn: free(s.creditColumn),
    descriptions: s.descriptions.map(free) as MappingState["descriptions"],
    merchant: free(s.merchant),
    reference: free(s.reference),
    currency: free(s.currency),
    fee: free(s.fee),
    shopAmount: free(s.shopAmount),
    shopCurrency: free(s.shopCurrency),
    statusColumn: free(s.statusColumn),
    statusKeep: s.statusColumn === column ? [] : s.statusKeep,
    directions: s.directionColumn === column ? {} : s.directions,
    hints: s.hints.filter((h) => h !== column),
  };
  // A single role moves: the column that held it is freed.
  const take = (field: keyof MappingState) => ({ ...next, [field]: column });
  switch (role) {
    case "ignore":
      return next;
    case "date":
      return take("dateColumn");
    case "amount":
      return take("amountColumn");
    case "direction":
      return { ...take("directionColumn"), directions: {} };
    case "debit":
      return take("debitColumn");
    case "credit":
      return take("creditColumn");
    case "merchant":
      return take("merchant");
    case "reference":
      return take("reference");
    case "currency":
      return take("currency");
    case "fee":
      return take("fee");
    case "shop_amount":
      return take("shopAmount");
    case "shop_currency":
      return take("shopCurrency");
    case "status":
      return { ...take("statusColumn"), statusKeep: [] };
    case "hint":
      return { ...next, hints: [...next.hints, column] };
    default: {
      const slot = Number(role.slice("description".length)) - 1;
      const descriptions = [...next.descriptions] as MappingState["descriptions"];
      descriptions[slot] = column;
      return { ...next, descriptions };
    }
  }
}

/** Switching the amount mode keeps every column choice; only the active mode's roles count. */
export const withAmountMode = (s: MappingState, mode: AmountMode): MappingState => ({ ...s, amountMode: mode });

/** The chips for a direction or status column: the sample's values, plus any the format already lists. */
export function chipValues(fromSample: string[] | undefined, saved: string[]): string[] {
  const out = [...(fromSample ?? [])];
  for (const v of saved) if (!out.some((o) => o.trim().toLowerCase() === v.trim().toLowerCase())) out.push(v);
  return out;
}

export const toggleKeep = (s: MappingState, value: string): MappingState => ({
  ...s,
  statusKeep: s.statusKeep.includes(value) ? s.statusKeep.filter((v) => v !== value) : [...s.statusKeep, value],
});

export const setDirection = (s: MappingState, value: string, choice: DirectionChoice): MappingState => ({
  ...s,
  directions: { ...s.directions, [value]: choice },
});

/** "Category: Groceries · Note: Refund" for a review row's read-only hints. */
export function hintsText(hints: { column: string; value: string }[] | undefined): string {
  return (hints ?? []).map((h) => `${h.column}: ${h.value}`).join(" · ");
}

// ---- 064: skip rows by a column's value ----

export const addSkipRule = (s: MappingState): MappingState => ({ ...s, skipRules: [...s.skipRules, { column: "", values: [], known: [] }] });

export const removeSkipRule = (s: MappingState, index: number): MappingState => ({ ...s, skipRules: s.skipRules.filter((_, i) => i !== index) });

const editSkipRule = (s: MappingState, index: number, edit: (r: SkipRuleState) => SkipRuleState): MappingState => ({ ...s, skipRules: s.skipRules.map((r, i) => (i === index ? edit(r) : r)) });

/** Another column has other values, so the ticked ones go. */
export const setSkipColumn = (s: MappingState, index: number, column: string): MappingState => editSkipRule(s, index, () => ({ column, values: [], known: [] }));

export const toggleSkipValue = (s: MappingState, index: number, value: string): MappingState =>
  editSkipRule(s, index, (r) => ({ ...r, values: r.values.includes(value) ? r.values.filter((v) => v !== value) : [...r.values, value] }));

/** "New value: Tipo = Prelievo" for a row whose skip column holds a value the sample never had. */
export function newValueText(values: { column: string; value: string }[] | undefined): string | null {
  return values?.length ? `New value: ${values.map((v) => `${v.column} = ${v.value}`).join(", ")}` : null;
}
