// Ticket 053 §4: the desktop Splitwise imports. The preview is a table with every row and a column
// per person, status chips filter it, the balance check sits in a panel beside it, and both
// screens send exactly the phone pages' request bodies (one hook each, no copy).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Outlet, Route, Routes } from "react-router-dom";

import { ROUTER_FUTURE } from "../../lib/router";
import SplitwiseApiImport from "../../pages/SplitwiseApiImport";
import SplitwiseImport from "../../pages/SplitwiseImport";
import { resetWidth, setWidth } from "../testing";
import DesktopSplitwiseApiImport from "./DesktopSplitwiseApiImport";
import DesktopSplitwiseImport from "./DesktopSplitwiseImport";

beforeEach(() => setWidth(1440));
afterEach(() => {
  vi.unstubAllGlobals();
  resetWidth();
});

const ME = {
  authenticated: true,
  profile: { id: 1, display_name: "Ann", email: "a@x.it", main_group_id: 7, email_verified: true, has_password: true, google_linked: false },
  guest_memberships: [],
  guest_refused: [],
  google_enabled: false,
  registration_open: false,
  can_register: false,
  email_enabled: false,
  push_public_key: null,
  time_zone: "Europe/Rome",
  version: { commit: null, deployed_at: null },
};

// ---- CSV ----

const GROUP = {
  id: 7,
  name: "Home",
  currency: "EUR",
  is_main: true,
  link_active: null,
  is_solo: false,
  share_token: "t",
  my_member_id: 70,
  members: [
    { id: 70, display_name: "Ann", profile_id: 1, is_guest: false, status: "joined" },
    { id: 71, display_name: "Bea", profile_id: 2, is_guest: false, status: "joined" },
  ],
};
const FILE = {
  rows: 5,
  date_from: "2026-01-03",
  date_to: "2026-01-09",
  currencies: ["EUR", "USD"],
  decimal: ".",
  date_format: "YYYY-MM-DD",
  date_ambiguous: false,
  people: [
    { name: "Ann", has_amounts: true, suggested_member_id: 70, suggested_profile_id: null, suggested_new: false, remembered: false },
    { name: "Bea", has_amounts: true, suggested_member_id: 71, suggested_profile_id: null, suggested_new: false, remembered: false },
  ],
};
const t = (over: Record<string, unknown>) => ({
  ref: "1",
  date: "2026-01-03",
  description: "Groceries",
  category: "Food and drink › Groceries",
  amount_cents: 3000,
  currency: "EUR",
  original_amount_cents: null,
  original_currency: null,
  converted: false,
  status: "shared",
  skip_reason: null,
  payers: [{ name: "Ann", cents: 3000 }],
  shares: [
    { name: "Ann", cents: 1500 },
    { name: "Bea", cents: 1500 },
  ],
  ...over,
});
const TABLE = [
  t({}),
  t({ ref: "2", description: "Taxi NYC", amount_cents: 1850, original_amount_cents: 2000, original_currency: "USD", converted: true, shares: [{ name: "Ann", cents: 925 }, { name: "Bea", cents: 925 }] }),
  t({ ref: "3", description: "Haircut", status: "personal", amount_cents: 2500, payers: [{ name: "Bea", cents: 2500 }], shares: [{ name: "Bea", cents: 2500 }] }),
  t({ ref: "4", description: "", category: "", status: "payment", amount_cents: 1000, payers: [{ name: "Bea", cents: 1000 }], shares: [{ name: "Ann", cents: 1000 }] }),
  t({ ref: "5", description: "Old dinner", status: "skipped", skip_reason: "existing", payers: [], shares: [] }),
];
const CSV_PREVIEW = {
  file: FILE,
  mapped: true,
  counts: {
    expenses: 3,
    payments: 1,
    skipped: { existing: 1, zero_cost: 0, no_effect: 0, personal_skipped: 0 },
    personal: { total: 0, by_marker: 0, by_hand: 0, skipped: 0, unresolved: 0 },
    adjusted: 0,
    foreign: 1,
    unknown_categories: 0,
  },
  rows: [],
  table: TABLE,
  balances: [
    { name: "Ann", currency: "EUR", file_cents: 575, ours_cents: 575, whole_group_cents: null, status: "ok", deleted_cents: 0 },
    { name: "Bea", currency: "EUR", file_cents: -575, ours_cents: -575, whole_group_cents: null, status: "ok", deleted_cents: 0 },
  ],
  personal_rows: [],
  only_ours: [],
  deleted_here: [],
  errors: [],
  other_route_present: false,
  can_import: true,
  refusal_code: null,
  refusal: null,
  rates_missing: [],
  home_rates_missing: [],
};
const CSV_RESULT = { batch_id: 1, created_expenses: 3, created_payments: 1, skipped: 1, adjusted: 0, created_personal: 1, members_created: [], accounts_added: [] };

type Sent = { path: string; body: unknown };

const formEntries = (fd: FormData) => [...fd.entries()].map(([k, v]) => [k, v instanceof File ? `file:${v.name}:${v.size}` : v]);

function mockCsv(): Sent[] {
  const sent: Sent[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      if (path === "/me") return new Response(JSON.stringify(ME), { status: 200 });
      if (path.startsWith("/splitwise/people/")) return new Response(JSON.stringify({ accounts: [], remembered: [] }), { status: 200 });
      sent.push({ path, body: init?.body instanceof FormData ? formEntries(init.body) : init?.body ?? null });
      if (path.endsWith("/splitwise-csv/preview")) return new Response(JSON.stringify(CSV_PREVIEW), { status: 200 });
      if (path.endsWith("/splitwise-csv/import")) return new Response(JSON.stringify(CSV_RESULT), { status: 201 });
      return new Response("[]", { status: 200 });
    }),
  );
  return sent;
}

function renderCsv(page: ReactElement) {
  document.cookie = "csrftoken=tok";
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter future={ROUTER_FUTURE} initialEntries={["/g/7/splitwise-import"]}>
        <Routes>
          <Route path="/g/7" element={<Outlet context={GROUP} />}>
            <Route path="splitwise-import" element={page} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function csvToPreview(opts: { newBea?: boolean } = {}) {
  const file = new File(["Date,Description\n"], "home.csv", { type: "text/csv" });
  fireEvent.change(await screen.findByTestId("splitwise-file"), { target: { files: [file] } });
  fireEvent.click(await screen.findByRole("button", { name: "Match people" }));
  if (opts.newBea) fireEvent.change(await screen.findByLabelText("Match Bea"), { target: { value: "new" } });
  fireEvent.click(await screen.findByRole("button", { name: "Next" }));
  fireEvent.click(await screen.findByRole("button", { name: "Preview" }));
  await screen.findByTestId("splitwise-balances");
}

const previewTable = () => screen.getByRole("table", { name: "Preview rows" });
const bodyRows = () => within(previewTable()).getAllByRole("row").slice(1);

test("test_csv_preview_table_has_a_column_per_person", async () => {
  mockCsv();
  renderCsv(<DesktopSplitwiseImport />);
  await csvToPreview();
  const headers = within(previewTable())
    .getAllByRole("columnheader")
    .map((h) => h.textContent?.replace(/[▲▼]/g, "").trim());
  expect(headers).toEqual(["Date", "Description", "Category", "Amount", "Currency", "Converted (EUR)", "Ann", "Bea", "Status"]);
  // Every row of `table`, not the phone's first 20 `rows` (empty here).
  expect(bodyRows()).toHaveLength(5);
  const cells = (i: number) => within(bodyRows()[i]).getAllByRole("cell").map((c) => c.textContent);
  expect(cells(0)).toEqual(["2026-01-03", "Groceries", "Food and drink › Groceries", "30.00", "EUR", "", "15.00", "15.00", "Shared"]);
  // A foreign row: its own amount and currency, the group-currency figure, and the Converted mark.
  expect(cells(1)).toEqual(["2026-01-03", "Taxi NYC", "Food and drink › Groceries", "20.00", "USD", "18.50", "9.25", "9.25", "SharedConverted"]);
  expect(cells(2).slice(6)).toEqual(["", "25.00", "Personal"]);
  expect(cells(4).at(-1)).toBe("Skipped · already imported");
});

test("test_status_filter_shows_only_that_status", async () => {
  mockCsv();
  renderCsv(<DesktopSplitwiseImport />);
  await csvToPreview();
  const chip = (name: RegExp) => within(screen.getByRole("group", { name: "Show rows" })).getByRole("button", { name });
  const descriptions = () => bodyRows().map((r) => within(r).getAllByRole("cell")[1].textContent);

  fireEvent.click(chip(/^Payment/));
  expect(chip(/^Payment/)).toHaveAttribute("aria-pressed", "true");
  expect(bodyRows()).toHaveLength(1);
  expect(within(bodyRows()[0]).getAllByRole("cell").at(-1)).toHaveTextContent("Payment");

  fireEvent.click(chip(/^Personal/));
  expect(descriptions()).toEqual(["Haircut"]);
  fireEvent.click(chip(/^Converted/));
  expect(descriptions()).toEqual(["Taxi NYC"]);
  fireEvent.click(chip(/^Skipped/));
  expect(descriptions()).toEqual(["Old dinner"]);
  fireEvent.click(chip(/^Shared/));
  expect(descriptions()).toEqual(["Groceries", "Taxi NYC"]);
  fireEvent.click(chip(/^All/));
  expect(bodyRows()).toHaveLength(5);
});

test("test_balance_panel_is_beside_the_table", async () => {
  mockCsv();
  renderCsv(<DesktopSplitwiseImport />);
  await csvToPreview();
  const layout = screen.getByTestId("sw-preview-layout");
  const panel = screen.getByTestId("sw-balance-panel");
  // Two columns of one grid: the table first, the panel to its right (not under it).
  expect(layout.className).toMatch(/\bgrid\b/);
  expect(layout.className).toContain("grid-cols-[minmax(0,1fr)_var(--panel-width)]");
  expect([...layout.children]).toHaveLength(2);
  expect(layout.children[0]).toContainElement(previewTable());
  expect(layout.children[1]).toBe(panel);
  // The balance check and the Import button live in the panel, Import in its sticky footer.
  expect(within(panel).getByTestId("splitwise-balances")).toHaveTextContent("Ann");
  expect(panel).not.toContainElement(previewTable());
  const actions = within(panel).getByTestId("sw-panel-actions");
  expect(actions.className).toContain("sticky");
  expect(within(actions).getByRole("button", { name: "Import" })).toBeEnabled();
});

// ---- API ----

const KEY = "sw-vitest-key-123456";
const LIST = {
  me: { id: 9001, name: "Ann Rossi" },
  groups: [{ id: 7100, name: "Casa", members: [{ id: 9001, name: "Ann Rossi" }, { id: 9002, name: "Bea Bianchi" }], imported_into: [], imported_elsewhere: false }],
};
const STATS = {
  id: 7100,
  expenses: 3,
  payments: 1,
  deleted: 0,
  first_date: "2026-09-02",
  last_date: "2026-09-20",
  currencies: { EUR: 3, USD: 1 },
  suggested_currency: "EUR",
  people: [
    { sw_user_id: 9001, name: "Ann Rossi", has_amounts: true, is_me: true },
    { sw_user_id: 9002, name: "Bea Bianchi", has_amounts: true, is_me: false },
  ],
};
const EXPLAIN = {
  shown_diff_cents: -499,
  in_currency_cents: 976,
  rates_cents: 0,
  unexplained_cents: 0,
  rows: [{ sw_id: 55, date: "2026-09-10", description: "Museum", currency_code: "USD", cost_cents: 1952, own_cents: 976, x_cents: 976, why: "deleted_here", held_by: null }],
};
const API_PREVIEW = {
  splitwise_group_name: "Casa",
  target: { group_id: null, name: "Casa", currency: "EUR" },
  counts: { expenses: 2, personal: 0, payments: 1, foreign: 1, deleted_skipped: 0, zero_cost_skipped: 0, existing: 0, unknown_categories: 0, adjusted: 0 },
  unknown_category_names: [],
  rows: [],
  table: [t({ ref: "11" }), t({ ref: "12", description: "Museum NYC", converted: true, original_amount_cents: 1952, original_currency: "USD", amount_cents: 1800 })],
  balances: [
    { name: "Ann", currency: "EUR", splitwise_cents: -1250, ours_cents: -1250, ours_currency: "EUR", status: "ok", explain: null },
    { name: "Ann", currency: "USD", splitwise_cents: 976, ours_cents: 0, ours_currency: "EUR", status: "not_compared", explain: EXPLAIN },
  ],
  errors: [],
  other_route_present: false,
  can_import: true,
  nothing_new: false,
  refusal_code: null,
  refusal: null,
  imported_into: null,
  rates_missing: [],
  home_rates_missing: [],
};
const API_RESULT = { group_id: 12, group_name: "Casa", created_expenses: 2, created_payments: 1, accounts_added: [] };

function mockApiRoute(): Sent[] {
  const sent: Sent[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      const method = init?.method ?? "GET";
      if (path === "/me") return new Response(JSON.stringify(ME), { status: 200 });
      if (path.startsWith("/splitwise/people/")) return new Response(JSON.stringify({ accounts: [], remembered: [] }), { status: 200 });
      if (path === "/groups/") return new Response("[]", { status: 200 });
      const headers = (init?.headers ?? {}) as Record<string, string>;
      sent.push({ path: `${method} ${path} key=${headers["X-Splitwise-Key"] ?? ""}`, body: init?.body ? JSON.parse(String(init.body)) : null });
      const replies: Record<string, unknown> = {
        "/splitwise/groups/": LIST,
        "/splitwise/stats/": STATS,
        "/splitwise/preview/": API_PREVIEW,
        "/splitwise/import/": API_RESULT,
      };
      return new Response(JSON.stringify(replies[path] ?? {}), { status: path === "/splitwise/import/" ? 201 : 200 });
    }),
  );
  return sent;
}

function renderApi(page: ReactElement) {
  document.cookie = "csrftoken=tok";
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter future={ROUTER_FUTURE} initialEntries={["/import/splitwise"]}>
        <Routes>
          <Route path="/import/splitwise" element={page} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function apiToPreview(opts: { newBea?: boolean } = {}) {
  fireEvent.change(await screen.findByTestId("sw-key"), { target: { value: KEY } });
  fireEvent.click(screen.getByTestId("sw-fetch"));
  await screen.findByText(/3 expenses · 1 payment/);
  fireEvent.click(screen.getByTestId("sw-tick-7100"));
  fireEvent.click(screen.getByTestId("sw-start"));
  const preview = await screen.findByTestId("sw-preview");
  await waitFor(() => expect(preview).toBeEnabled());
  if (opts.newBea) fireEvent.change(screen.getByTestId("sw-person-9002"), { target: { value: "new" } });
  fireEvent.click(screen.getByTestId("sw-preview"));
  await screen.findByTestId("sw-import");
}

test("test_api_preview_shows_explain_rows_in_the_panel", async () => {
  mockApiRoute();
  renderApi(<DesktopSplitwiseApiImport />);
  await apiToPreview();
  const panel = screen.getByTestId("sw-balance-panel");
  const why = within(panel).getByTestId("sw-why-USD-Ann");
  expect(why).toHaveTextContent("Why it differs");
  expect(why).toHaveTextContent("In USD: Splitwise +9.76 more than the USD expenses imported");
  expect(why).toHaveTextContent("Museum: +9.76 USD, 10 Sep · not imported: deleted in this group");
  expect(why).toHaveTextContent("Rates and rounding: 0.00 EUR");
  // A compared line has no explanation; the table holds the rows, not the panel.
  expect(within(panel).queryByTestId("sw-why-EUR-Ann")).toBeNull();
  expect(within(panel).getAllByTestId("sw-balance-numbers")[1]).toHaveTextContent("Splitwise +9.76 USD · after import 0.00 EUR");
  expect(bodyRows()).toHaveLength(2);
  expect(within(previewTable()).getAllByRole("columnheader").map((h) => h.textContent?.replace(/[▲▼]/g, "").trim())).toContain("Converted (EUR)");
});

test("test_import_body_equals_the_phone_body", async () => {
  // CSV: the same file and choices on both layouts → the same forms, in the same order.
  const csvSent: Sent[][] = [];
  for (const page of [<SplitwiseImport key="p" />, <DesktopSplitwiseImport key="d" />]) {
    const sent = mockCsv();
    const view = renderCsv(page);
    await csvToPreview({ newBea: true });
    fireEvent.click(screen.getByRole("button", { name: "Import" }));
    await screen.findByTestId("splitwise-result");
    csvSent.push(sent);
    view.unmount();
    vi.unstubAllGlobals();
  }
  const [csvPhone, csvDesktop] = csvSent;
  expect(csvPhone.some((c) => c.path.endsWith("/splitwise-csv/import"))).toBe(true);
  expect(JSON.stringify(csvPhone.find((c) => c.path.endsWith("/import"))?.body)).toContain('"people"');
  expect(JSON.stringify(csvPhone.find((c) => c.path.endsWith("/import"))?.body)).toContain('\\"Bea\\":\\"new\\"');
  expect(csvDesktop).toEqual(csvPhone);

  // API: the same key, group and choices → the same JSON bodies and the key in the header only.
  const apiSent: Sent[][] = [];
  for (const page of [<SplitwiseApiImport key="p" />, <DesktopSplitwiseApiImport key="d" />]) {
    const sent = mockApiRoute();
    const view = renderApi(page);
    await apiToPreview({ newBea: true });
    fireEvent.click(screen.getByTestId("sw-import"));
    await screen.findByTestId("sw-result");
    apiSent.push(sent);
    view.unmount();
    vi.unstubAllGlobals();
  }
  const [apiPhone, apiDesktop] = apiSent;
  const imported = apiPhone.find((c) => c.path.startsWith("POST /splitwise/import/"));
  expect(imported?.path).toBe(`POST /splitwise/import/ key=${KEY}`);
  expect(imported?.body).toMatchObject({ splitwise_group_id: 7100, people: { "9001": "me", "9002": "new" } });
  expect(apiDesktop).toEqual(apiPhone);
});
