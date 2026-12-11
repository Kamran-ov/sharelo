// Ticket 060 on the phone: the import page offers only MY formats (empty state links to
// Settings), the upload control shows the chosen file, money-in rows offer Link / Skip only,
// and hints show read-only.
import { fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Outlet, Route, Routes } from "react-router-dom";

import FilePicker from "./components/FilePicker";
import { makeGroup, mockApi, tree } from "./desktop/testkit";
import { ROUTER_FUTURE } from "./lib/router";
import BankImport from "./pages/BankImport";

const PROFILE = { id: 1, email: "ann@example.com", display_name: "Ann", main_group_id: 1, email_verified: true, has_password: true, google_linked: false };
const ME = { authenticated: true, profile: PROFILE, guest_memberships: [], time_zone: "Europe/Rome" };
const suggestion = { category: 12, category_name: "Groceries", decision: "shared", preset: "equal", params: {}, basis: "hint", rule: null, description: "Tesco", times_used: 0 };

function row(id: number, over: Record<string, unknown> = {}) {
  return {
    id,
    date: "2026-11-12",
    amount_cents: 3000,
    currency: "EUR",
    description: "Refund",
    merchant: "Amazon",
    source: "bank",
    direction: "out",
    hints: [] as { column: string; value: string }[],
    status: "pending",
    suggestion,
    possibly_recorded: null,
    possibly_reimported: null,
    bulk_eligible: false,
    result: null,
    ...over,
  };
}

function list(rows: ReturnType<typeof row>[]) {
  return {
    rows,
    counts: { to_review: rows.length, suggested: 0, possibly_added: 0, done: 0, skipped: 0 },
    bulk: { count: 0, totals: [] },
    category_splits: { "12": { preset: "equal", params: {} } },
  };
}

function renderPage() {
  document.cookie = "csrftoken=tok";
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter future={ROUTER_FUTURE} initialEntries={["/g/1/bank-import"]}>
        <Routes>
          <Route path="/g/1" element={<Outlet context={makeGroup()} />}>
            <Route path="bank-import" element={<BankImport />} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

test("test_no_formats_shows_only_the_empty_state_linking_to_settings", async () => {
  const calls = mockApi({
    "GET /me": () => ({ json: ME }),
    "GET /categories/": () => ({ json: tree }),
    "GET /bank-formats/": () => ({ json: [] }),
    "GET /groups/1/bank-rows/": () => ({ json: list([]) }),
  });
  renderPage();
  const empty = await screen.findByTestId("no-bank-formats");
  const link = within(empty).getByRole("link", { name: /Create one in Settings › Bank formats/ });
  expect(link).toHaveAttribute("href", `/settings/bank-formats/new?from=${encodeURIComponent("/g/1/bank-import")}`);
  // No format, no file control, no import button: nothing can be uploaded.
  expect(screen.queryByLabelText("Bank file")).toBeNull();
  expect(screen.queryByTestId("bank-import-file")).toBeNull();
  expect(calls.some((c) => c.method === "POST")).toBe(false);
});

test("test_guest_sees_create_an_account_and_no_upload", async () => {
  mockApi({
    "GET /me": () => ({ json: { authenticated: false, profile: null, guest_memberships: [1] } }),
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/bank-rows/": () => ({ json: list([]) }),
  });
  renderPage();
  expect(await screen.findByTestId("bank-guest")).toHaveTextContent("Create an account to import bank files");
});

test("test_money_in_row_offers_link_and_skip_only_and_shows_hints", async () => {
  mockApi({
    "GET /me": () => ({ json: ME }),
    "GET /categories/": () => ({ json: tree }),
    "GET /bank-formats/": () => ({ json: [] }),
    "GET /groups/1/bank-rows/": () => ({
      json: list([row(1, { direction: "in", hints: [{ column: "Category", value: "Shopping" }] }), row(2, { description: "Tesco", merchant: "Tesco", hints: [{ column: "Category", value: "Groceries" }] })]),
    }),
    "GET /groups/1/bank-rows/1/link-targets": () => ({ json: [{ id: 55, description: "Amazon order", date: "2026-11-08", amount_cents: 4500, currency: "EUR" }] }),
  });
  renderPage();
  const cards = await screen.findAllByTestId("bank-row");
  const refund = cards.find((c) => c.getAttribute("data-direction") === "in")!;
  expect(within(refund).getByTestId("money-in-badge")).toHaveTextContent("Money in");
  expect(within(refund).getByTestId("row-hints")).toHaveTextContent("Category: Shopping");
  const buttons = within(refund)
    .getAllByRole("button")
    .map((b) => b.textContent);
  expect(buttons).toEqual(["Link to an expense", "Skip"]);
  const out = cards.find((c) => c.getAttribute("data-direction") !== "in")!;
  expect(within(out).getByTestId("row-hints")).toHaveTextContent("Category: Groceries");
  expect(within(out).getByRole("button", { name: "Shared" })).toBeInTheDocument();
  fireEvent.click(within(refund).getByTestId("refund-link"));
  expect(await screen.findByText(/Amazon order/)).toBeInTheDocument();
});

test("test_file_picker_is_a_button_and_shows_the_chosen_name", () => {
  const picked: File[] = [];
  const { rerender } = render(<FilePicker label="Bank file" file={null} onFile={(f) => picked.push(f)} />);
  expect(screen.getByRole("button", { name: "Choose file" })).toBeInTheDocument();
  const file = new File(["x"], "wise.csv", { type: "text/csv" });
  fireEvent.change(screen.getByLabelText("Bank file"), { target: { files: [file] } });
  expect(picked).toEqual([file]);
  rerender(<FilePicker label="Bank file" file={file} onFile={() => undefined} />);
  expect(screen.getByTestId("file-picker-name")).toHaveTextContent("wise.csv");
  const dropped = new File(["y"], "drop.xlsx");
  fireEvent.drop(screen.getByTestId("file-picker"), { dataTransfer: { files: [dropped] } });
  expect(picked).toEqual([file]); // rerendered with a no-op handler
});
