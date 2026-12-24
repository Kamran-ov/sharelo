import { fireEvent, screen, waitFor, within } from "@testing-library/react";

import type { BankFormat } from "../api";
import { mockApi, renderWith } from "../desktop/testkit";
import BankFormatEditor from "./BankFormatEditor";

// Ticket 064: a disabled Save says what is missing, and each item leads to its field.

const COLUMNS = ["Data", "Tipo", "Importo", "Descrizione"];
const VALUES: Record<string, string[]> = { Tipo: ["Pagamento", "Cambio valuta"] };
const guesses = {
  date_column: "Data", date_format: "DD/MM/YYYY", amount_mode: "signed", amount_column: "Importo", debit_column: null, credit_column: null, money_out: "negative",
  decimal: ".", thousands: null, description_columns: ["Descrizione"], merchant_column: null, reference_column: null, currency_column: null, direction_column: null,
  direction_out: [], direction_in: [], status_column: null, status_keep: [], hint_columns: [], fee_column: null, shop_amount_column: null, shop_currency_column: null,
};
const sniff = (over: Record<string, unknown> = {}, header: number | null = 1) => ({
  file_type: "csv", sheets: [], sheet: null, encoding: "utf-8", delimiter: ",", header_row: header, diff: null, lines: [{ line: 1, cells: COLUMNS }],
  columns: header === null ? [] : COLUMNS.map((name) => ({ name, key: name.toLowerCase(), values: VALUES[name] ?? ["x"], distinct: name === "Descrizione" ? 99 : (VALUES[name] ?? ["x"]).length })),
  guesses: { ...guesses, ...over },
});
const preview = (errors = 0) => ({
  header_row: 1, columns: COLUMNS, clean: errors === 0, counts: { out: 2, in: 0, skipped: 0, ignored: 0, errors, identical: 0, payment_groups: 0 },
  skipped: {}, totals: [], file_errors: [], rows: [],
});

function renderEditor(over: Record<string, unknown> = {}, errors = 0, header: number | null = 1) {
  mockApi({});
  // The editor posts forms, which the shared mock would try to parse as JSON.
  const forms: { path: string; form: FormData }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    forms.push({ path: url, form: init!.body as FormData });
    const body = url.endsWith("/sniff") ? sniff(over, header) : url.endsWith("/preview") ? preview(errors) : { id: 1 };
    return new Response(JSON.stringify(body), { status: 200 });
  }));
  const file = new File(["x"], "m.csv", { type: "text/csv" });
  renderWith(<BankFormatEditor desktop mode={{ kind: "create" }} initialFile={file} onSaved={() => {}} onCancel={() => {}} />);
  return forms;
}

const saveButton = () => screen.getByTestId("save-format") as HTMLButtonElement;
const blocker = (name: string) => within(screen.getByTestId("save-blockers")).getByRole("button", { name });
const nameField = () => screen.getByTestId("format-name");

afterEach(() => vi.unstubAllGlobals());

test("test_save_turns_on_when_the_last_blocker_is_gone", async () => {
  renderEditor();
  await screen.findByTestId("preview-summary");
  expect(saveButton().disabled).toBe(true);
  expect(blocker("name")).toBeInTheDocument();
  fireEvent.change(nameField(), { target: { value: "Bank" } });
  await waitFor(() => expect(saveButton().disabled).toBe(false));
  expect(screen.queryByTestId("save-blockers")).toBeNull();
});

test("test_click_focuses_the_field", async () => {
  renderEditor({ date_format: null, date_column: null, decimal: null });
  await screen.findByTestId("skip-rules");
  fireEvent.click(blocker("name"));
  expect(nameField()).toHaveFocus();
  fireEvent.click(blocker("date format"));
  expect(screen.getByRole("combobox", { name: "Date format" })).toHaveFocus();
  fireEvent.click(blocker("decimal separator"));
  expect(screen.getByRole("combobox", { name: "Decimal separator" })).toHaveFocus();
  // A missing column role: the first column nobody uses yet.
  fireEvent.click(blocker("date column"));
  expect(screen.getByRole("combobox", { name: "Role of Data" })).toHaveFocus();
});

test("test_every_blocker_has_a_field_to_jump_to", async () => {
  const everywhere = new Set<string>();
  const check = () => {
    for (const b of within(screen.getByTestId("save-blockers")).queryAllByRole("button")) {
      everywhere.add(b.textContent!);
      (document.activeElement as HTMLElement | null)?.blur();
      fireEvent.click(b);
      expect(document.activeElement, b.textContent!).not.toBe(document.body);
    }
  };
  renderEditor({ date_format: null, date_column: null, decimal: null, amount_column: null, description_columns: [], status_column: "Tipo" });
  await screen.findByTestId("skip-rules");
  fireEvent.click(screen.getByTestId("add-skip-rule"));
  check();
  fireEvent.click(screen.getByTestId("amount-mode-direction"));
  fireEvent.change(screen.getByRole("combobox", { name: "Role of Tipo" }), { target: { value: "direction" } });
  fireEvent.change(screen.getByRole("combobox", { name: "Skip column 1" }), { target: { value: "Tipo" } });
  check();
  fireEvent.click(screen.getByTestId("amount-mode-debit_credit"));
  check();
  expect([...everywhere].sort()).toEqual(
    ["name", "date column", "date format", "decimal separator", "amount column", "description column", "which statuses to keep", "column to skip rows by", "which direction is money out", "which “Tipo” values to skip", "money out column", "money in column"].sort(),
  );
});

test("test_lines_that_cannot_be_read_are_a_blocker_and_lead_to_the_preview", async () => {
  renderEditor({}, 3);
  await screen.findByTestId("preview-summary");
  fireEvent.click(blocker("3 lines cannot be read"));
  expect(document.activeElement).toHaveAttribute("data-field", "preview");
});

test("test_an_unfound_header_line_can_be_chosen", async () => {
  renderEditor({}, 0, null);
  await screen.findByText("File settings");
  fireEvent.click(blocker("the line with the column names"));
  expect(screen.getByRole("combobox", { name: "Header line" })).toHaveFocus();
});

test("test_skip_rule_chips_go_into_the_saved_mapping", async () => {
  const forms = renderEditor();
  await screen.findByTestId("preview-summary");
  fireEvent.click(screen.getByTestId("add-skip-rule"));
  const column = screen.getByRole("combobox", { name: "Skip column 1" }) as HTMLSelectElement;
  // Too many different values to pick from: offered, but not choosable.
  expect([...column.options].find((o) => o.value === "Descrizione")!.disabled).toBe(true);
  fireEvent.change(column, { target: { value: "Tipo" } });
  fireEvent.click(screen.getByTestId("skip-Cambio valuta"));
  fireEvent.change(nameField(), { target: { value: "Bank" } });
  await waitFor(() => expect(saveButton().disabled).toBe(false));
  fireEvent.click(saveButton());
  await waitFor(() => expect(forms.at(-1)!.path).toBe("/api/bank-formats/"));
  expect(JSON.parse(forms.at(-1)!.form.get("mapping") as string).skip_rules).toEqual([{ column: "Tipo", values: ["Cambio valuta"] }]);
});

test("test_without_a_sample_the_known_values_can_be_changed_but_no_rule_added", () => {
  mockApi({});
  const mapping = {
    file_type: "csv", sheet: null, encoding: null, delimiter: ",", date_column: "Data", date_format: "DD/MM/YYYY", amount: { mode: "signed", column: "Importo", money_out: "negative" },
    decimal: ".", thousands: null, description_columns: ["Descrizione"], merchant_column: null, reference_column: null, currency_column: null, fee_column: null, hint_columns: [], status: null, money_in: false,
    skip_rules: [{ column: "Tipo", values: ["Cambio valuta"], known: ["Pagamento", "Cambio valuta"] }],
  };
  const format = { id: 4, name: "Bank", file_type: "csv", columns: COLUMNS, column_keys: COLUMNS.map((c) => c.toLowerCase()), mapping } as unknown as BankFormat;
  renderWith(<BankFormatEditor mode={{ kind: "edit", format }} onSaved={() => {}} onCancel={() => {}} />);
  expect(screen.getByTestId("skip-Pagamento")).toBeInTheDocument();
  expect(screen.queryByTestId("add-skip-rule")).toBeNull();
  expect(saveButton().disabled).toBe(false);
  fireEvent.click(screen.getByTestId("skip-Cambio valuta"));
  expect(saveButton().disabled).toBe(true);
  expect(blocker("which “Tipo” values to skip")).toBeInTheDocument();
});
