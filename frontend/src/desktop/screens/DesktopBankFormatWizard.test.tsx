import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";

import type { BankSniff } from "../../api";
import BankFormatWizard from "../../pages/BankFormatWizard";
import { makeGroup, renderWith } from "../testkit";
import DesktopBankFormatWizard from "./DesktopBankFormatWizard";

const SNIFF: BankSniff = {
  encoding: "utf-8",
  delimiter: ";",
  header_row: 1,
  columns: ["Date", "Booked", "Text", "Amount"],
  guesses: {
    date_column: "Date",
    date_format: "DD/MM/YYYY",
    amount_mode: "signed",
    amount_column: "Amount",
    debit_column: null,
    credit_column: null,
    money_out: "negative",
    decimal: ",",
    thousands: ".",
    description_columns: ["Text"],
    merchant_column: null,
    reference_column: null,
    currency_column: null,
  },
  lines: [
    { line: 1, cells: ["Date", "Booked", "Text", "Amount"] },
    { line: 2, cells: ["31/02/2026", "01/03/2026", "ESSELUNGA", "-12,50"] },
    { line: 3, cells: ["02/03/2026", "02/03/2026", "FARMACIA", "-3,00"] },
  ],
};

interface FormCall {
  path: string;
  form: Record<string, string>;
}

/** The wizard sends FormData; record its text fields. A preview is clean once Booked is the date. */
function stubFetch(): FormCall[] {
  const calls: FormCall[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      const form: Record<string, string> = {};
      if (init?.body instanceof FormData) init.body.forEach((v, k) => typeof v === "string" && (form[k] = v));
      calls.push({ path, form });
      if (path.endsWith("/bank-formats/sniff")) return new Response(JSON.stringify(SNIFF), { status: 200 });
      if (path.endsWith("/bank-formats/preview")) {
        const clean = JSON.parse(form.mapping).date_column === "Booked";
        const rows = [{ line: 2, kind: clean ? "out" : "error", date: clean ? "2026-03-01" : null, amount_cents: 1250, currency: "EUR", description: "ESSELUNGA", merchant: null, errors: clean ? [] : [{ column: "Date", value: "31/02/2026", code: "date_invalid" }] }];
        const body = { header_row: 1, columns: SNIFF.columns, clean, counts: { out: clean ? 1 : 0, in_or_ignored: 0, errors: clean ? 0 : 1 }, totals: [], file_errors: [], rows };
        return new Response(JSON.stringify(body), { status: 200 });
      }
      return new Response(JSON.stringify({ code: "not_found", detail: "no route" }), { status: 404 });
    }),
  );
  return calls;
}

const file = new File(["x"], "bank.csv", { type: "text/csv", lastModified: 1 });
const props = { group: makeGroup(), file, mode: { kind: "create" } as const, stage: true, onDone: () => {}, onClose: () => {} };

const lastMapping = (calls: FormCall[]) => JSON.parse(calls.filter((c) => c.path.endsWith("/preview")).at(-1)!.form.mapping);

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("test_mapping_dropdowns_sit_above_each_column", async () => {
  stubFetch();
  renderWith(<DesktopBankFormatWizard {...props} />);
  const table = await screen.findByRole("table", { name: "File" });
  const [roles, names] = within(table).getAllByRole("row");
  const selects = within(roles).getAllByRole("combobox") as HTMLSelectElement[];
  expect(selects.map((s) => s.getAttribute("aria-label"))).toEqual(SNIFF.columns.map((c) => `Role of ${c}`));
  expect(selects.map((s) => s.value)).toEqual(["date", "ignore", "description1", "amount"]);
  expect(within(names).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Line", ...SNIFF.columns]);
  // The lines under the column names, cell under its column.
  const body = within(table).getAllByRole("row").slice(2);
  expect(body.map((r) => within(r).getAllByRole("cell").map((c) => c.textContent))).toEqual([
    ["2", "31/02/2026", "01/03/2026", "ESSELUNGA", "-12,50"],
    ["3", "02/03/2026", "02/03/2026", "FARMACIA", "-3,00"],
  ]);
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("test_role_change_sends_the_same_mapping_as_the_phone_wizard", async () => {
  // Phone: name → Next → the Date select. Desktop: the role dropdown above Booked.
  const phone = stubFetch();
  renderWith(<BankFormatWizard {...props} />);
  fireEvent.change(await screen.findByTestId("format-name"), { target: { value: "Intesa" } });
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  fireEvent.change(await screen.findByRole("combobox", { name: "Date" }), { target: { value: "Booked" } });
  fireEvent.change(screen.getByRole("combobox", { name: "Description, part 2" }), { target: { value: "Date" } });
  await waitFor(() => expect(lastMapping(phone).date_column).toBe("Booked"));
  await waitFor(() => expect(lastMapping(phone).description_columns).toEqual(["Text", "Date"]));
  cleanup();
  vi.unstubAllGlobals();

  const desktop = stubFetch();
  renderWith(<DesktopBankFormatWizard {...props} />);
  fireEvent.change(await screen.findByRole("combobox", { name: "Role of Booked" }), { target: { value: "date" } });
  fireEvent.change(screen.getByRole("combobox", { name: "Role of Date" }), { target: { value: "description2" } });
  await waitFor(() => expect(lastMapping(desktop).description_columns).toEqual(["Text", "Date"]));
  expect(lastMapping(desktop)).toEqual(lastMapping(phone));
  const header = (calls: FormCall[]) => calls.filter((c) => c.path.endsWith("/preview")).at(-1)!.form.header_row;
  expect(header(desktop)).toBe(header(phone));
});

test("test_save_disabled_until_preview_clean", async () => {
  stubFetch();
  renderWith(<DesktopBankFormatWizard {...props} />);
  fireEvent.change(await screen.findByTestId("format-name"), { target: { value: "Intesa" } });
  expect(await screen.findByTestId("cell-error")).toHaveTextContent("Date “31/02/2026”: not a date in this format");
  const save = screen.getByTestId("save-format");
  expect(save).toBeDisabled();
  expect(save).toHaveTextContent("Save and import");
  fireEvent.change(screen.getByRole("combobox", { name: "Role of Booked" }), { target: { value: "date" } });
  await waitFor(() => expect(screen.getByTestId("save-format")).toBeEnabled());
  expect(screen.queryByTestId("cell-error")).toBeNull();
  // A blank name turns it off again, as on the phone.
  fireEvent.change(screen.getByTestId("format-name"), { target: { value: " " } });
  expect(screen.getByTestId("save-format")).toBeDisabled();
});
