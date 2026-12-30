import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import { LOST_ANSWER } from "./lib/splitwiseApi";
import SplitwiseApiImport from "./pages/SplitwiseApiImport";

afterEach(() => vi.unstubAllGlobals());

const KEY = "sw-vitest-key-123456";
const ME = {
  authenticated: true,
  profile: { id: 1, display_name: "Ann", email: "a@x.it", main_group_id: 1, email_verified: true, has_password: true, google_linked: false },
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
const LIST = {
  me: { id: 9001, name: "Ann Rossi" },
  groups: [{ id: 7100, name: "Casa", members: [{ id: 9001, name: "Ann Rossi" }, { id: 9002, name: "Bea Bianchi" }], imported_into: [], imported_elsewhere: false }],
};
const STATS = {
  id: 7100,
  expenses: 3,
  payments: 1,
  deleted: 1,
  first_date: "2026-09-02",
  last_date: "2026-09-20",
  currencies: { EUR: 4 },
  suggested_currency: "EUR",
  people: [
    { sw_user_id: 9001, name: "Ann Rossi", has_amounts: true, is_me: true },
    { sw_user_id: 9002, name: "Bea Bianchi", has_amounts: true, is_me: false },
  ],
};
const preview = (can_import: boolean) => ({
  splitwise_group_name: "Casa",
  target: { group_id: null, name: "Casa", currency: "EUR" },
  counts: { expenses: 3, personal: 0, payments: 1, foreign: 0, deleted_skipped: 1, zero_cost_skipped: 0, existing: 0, unknown_categories: 0, adjusted: 0 },
  unknown_category_names: [],
  rows: [],
  balances: [{ name: "Ann", currency: "EUR", splitwise_cents: -1250, ours_cents: can_import ? -1250 : 1250, status: can_import ? "ok" : "diff" }],
  errors: [],
  other_route_present: false,
  can_import,
  nothing_new: false,
  refusal_code: can_import ? null : "balance_mismatch",
  refusal: can_import ? null : "Balances differ for Ann",
  imported_into: null,
});

let knownPeople: { accounts: unknown[]; remembered: unknown[] } = { accounts: [], remembered: [] };
afterEach(() => {
  knownPeople = { accounts: [], remembered: [] };
});

type Reply = { status: number; body: unknown };
type Call = { method: string; path: string; body: string; key: string | null };

function mockApi(replies: Record<string, Reply[]>) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      const method = init?.method ?? "GET";
      if (path === "/me") return new Response(JSON.stringify(ME), { status: 200 });
      // 050: accounts and remembered matches; nobody to add, nothing remembered.
      if (path.startsWith("/splitwise/people/")) return new Response(JSON.stringify(knownPeople), { status: 200 });
      if (path === "/groups/") return new Response("[]", { status: 200 });
      const headers = (init?.headers ?? {}) as Record<string, string>;
      calls.push({ method, path, body: String(init?.body ?? ""), key: headers["X-Splitwise-Key"] ?? null });
      const next = replies[`${method} ${path}`]?.shift() ?? { status: 200, body: {} };
      const text = typeof next.body === "string" ? next.body : JSON.stringify(next.body);
      return new Response(text, { status: next.status });
    }),
  );
  return calls;
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/import/splitwise"]}>
        <Routes>
          <Route path="/import/splitwise" element={<SplitwiseApiImport />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function toPreview() {
  fireEvent.change(await screen.findByTestId("sw-key"), { target: { value: KEY } });
  fireEvent.click(screen.getByTestId("sw-fetch"));
  await screen.findByText(/3 expenses · 1 payment/);
  fireEvent.click(screen.getByTestId("sw-tick-7100"));
  fireEvent.click(screen.getByTestId("sw-start"));
  // It is there before the remembered matches are, and until then a click does nothing.
  await waitFor(() => expect(screen.getByTestId("sw-preview")).toBeEnabled());
  fireEvent.click(screen.getByTestId("sw-preview"));
  await screen.findByTestId("sw-preview-card");
}

const base = (previewReply: Reply, importReply?: Reply) => ({
  "POST /splitwise/groups/": [{ status: 200, body: LIST }],
  "POST /splitwise/stats/": [{ status: 200, body: STATS }],
  "POST /splitwise/preview/": [previewReply, { status: 200, body: preview(true) }],
  ...(importReply ? { "POST /splitwise/import/": [importReply] } : {}),
});

test("Import stays disabled while the balances differ", async () => {
  mockApi(base({ status: 200, body: preview(false) }));
  renderPage();
  await toPreview();
  expect(screen.getByText("Balances differ for Ann")).toBeInTheDocument();
  expect(screen.getByTestId("sw-import")).toBeDisabled();
});

test("Import is enabled when every balance matches", async () => {
  mockApi(base({ status: 200, body: preview(true) }));
  renderPage();
  await toPreview();
  expect(screen.getByTestId("sw-import")).toBeEnabled();
});

test("the key travels in the header only and is kept in no browser storage", async () => {
  const calls = mockApi(base({ status: 200, body: preview(true) }));
  const setItem = vi.spyOn(Storage.prototype, "setItem");
  renderPage();
  await toPreview();
  expect(calls.length).toBeGreaterThanOrEqual(3);
  for (const c of calls) {
    expect(c.key).toBe(KEY);
    expect(c.path).not.toContain(KEY);
    expect(c.body).not.toContain(KEY);
  }
  expect(setItem.mock.calls.flat().join(" ")).not.toContain(KEY);
  expect(JSON.stringify({ ...localStorage })).not.toContain(KEY);
  expect(JSON.stringify({ ...sessionStorage })).not.toContain(KEY);
});

test("a lost Import answer says it may have finished and offers Preview again", async () => {
  mockApi(base({ status: 200, body: preview(true) }, { status: 524, body: "<html>A timeout occurred</html>" }));
  renderPage();
  await toPreview();
  fireEvent.click(screen.getByTestId("sw-import"));
  const card = await screen.findByTestId("sw-lost-answer");
  expect(card).toHaveTextContent(LOST_ANSWER);
  fireEvent.click(screen.getByRole("button", { name: "Preview again" }));
  await waitFor(() => expect(screen.getByTestId("sw-import")).toBeEnabled());
});

test("a wrong key gets the clear message", async () => {
  mockApi({ "POST /splitwise/groups/": [{ status: 400, body: { code: "splitwise_key_invalid", detail: "x" } }] });
  renderPage();
  fireEvent.change(await screen.findByTestId("sw-key"), { target: { value: "nope" } });
  fireEvent.click(screen.getByTestId("sw-fetch"));
  expect(await screen.findByText(/did not accept this key/)).toBeInTheDocument();
});

test("the preview shows every balance label, unknown categories and foreign rows", async () => {
  const body = {
    ...preview(true),
    counts: { ...preview(true).counts, foreign: 1, unknown_categories: 1 },
    unknown_category_names: ["Crypto"],
    rows: [
      { sw_id: 8, kind: "expense", date: "2026-09-03", description: "Hotel", category: "Transportation › Hotel", unknown_category: null, amount_cents: 800, currency: "EUR", original_amount_cents: 1000, original_currency: "USD", paid_by: ["Bea"], paid_to: null },
    ],
    balances: [
      { name: "Ann", currency: "EUR", splitwise_cents: -100, ours_cents: -100, status: "ok" },
      { name: "Bea", currency: "EUR", splitwise_cents: 100, ours_cents: 101, status: "ok_adjusted" },
      { name: "Carl", currency: "EUR", splitwise_cents: 0, ours_cents: 5, status: "diff" },
      { name: "Ann", currency: "USD", splitwise_cents: -334, ours_cents: -267, status: "not_compared" },
    ],
  };
  mockApi(base({ status: 200, body }));
  renderPage();
  await toPreview();
  const counts = screen.getByTestId("sw-counts");
  expect(counts).toHaveTextContent("1 row in another currency, converted at ECB rates");
  expect(counts).toHaveTextContent("1 with a category we do not have (Crypto), put under Uncategorized › General");
  expect(screen.getByTestId("sw-rows")).toHaveTextContent("paid by Bea · 10.00 USD");
  const balances = screen.getByTestId("sw-balances");
  for (const label of ["✓ Equal", "✓ Equal after a 1-cent rounding fix", "✗ Differs", "Other currency, not compared"]) {
    expect(balances).toHaveTextContent(label);
  }
});

test("a refusal naming the group imported into offers Use <name>, which previews that group", async () => {
  const refused = { ...preview(false), refusal_code: "rows_in_other_group", refusal: "Already imported into Casa. Choose Casa as the target to see what is new.", imported_into: { group_id: 5, name: "Casa" }, balances: [] };
  const calls = mockApi({
    ...base({ status: 200, body: refused }),
    "GET /groups/5/": [{ status: 200, body: { id: 5, name: "Casa", currency: "EUR", is_main: false, link_active: true, is_solo: false, share_token: "t", my_member_id: 50, members: [{ id: 50, display_name: "Ann", profile_id: 1, is_guest: false, status: "joined" }, { id: 51, display_name: "Bea Bianchi", profile_id: null, is_guest: true, status: "unclaimed" }] } }],
  });
  renderPage();
  await toPreview();
  fireEvent.click(screen.getByRole("button", { name: "Use Casa" }));
  await waitFor(() => expect(screen.getByLabelText("Match Bea Bianchi")).toHaveValue("51"));
  fireEvent.click(screen.getByTestId("sw-preview"));
  await screen.findByTestId("sw-preview-card");
  const previews = calls.filter((c) => c.path === "/splitwise/preview/");
  expect(JSON.parse(previews[previews.length - 1].body).target).toEqual({ group_id: 5 });
  expect(JSON.parse(previews[previews.length - 1].body).people).toEqual({ "9001": "me", "9002": 51 });
});

// ---- 049: rates no source has ----

const RATES_MISSING = { currency: "VND", from: "2026-04-10", to: "2026-04-12", days: 2 };
const ratesMissing = () => ({
  ...preview(false),
  balances: [],
  refusal_code: "rates_missing",
  refusal: "No exchange rate for VND on 2 day(s) between 10 Apr 2026 and 12 Apr 2026. Enter one rate for those days.",
  rates_missing: [RATES_MISSING],
  home_rates_missing: [],
});

test("A rates_missing preview asks for one rate per currency and keeps Import disabled", async () => {
  mockApi(base({ status: 200, body: ratesMissing() }));
  renderPage();
  await toPreview();
  expect(screen.getByTestId("rate-prompt")).toHaveTextContent("VND · 2 days, 10 Apr 2026 – 12 Apr 2026");
  expect(screen.getByTestId("sw-import")).toBeDisabled();
  expect(screen.getByTestId("rate-check")).toBeDisabled();
  fireEvent.change(screen.getByTestId("rate-input-VND"), { target: { value: "-1" } });
  expect(screen.getByTestId("rate-check")).toBeDisabled();
});

test("Check again sends the typed rate as a string, and the import carries the same rates", async () => {
  const calls = mockApi(
    base({ status: 200, body: ratesMissing() }, { status: 201, body: { group_id: 5, group_name: "Casa", batch_id: 1, created_expenses: 3, created_payments: 1, skipped: 0, adjusted: 0, members_created: [], accounts_added: [] } }),
  );
  renderPage();
  await toPreview();
  fireEvent.change(screen.getByTestId("rate-input-VND"), { target: { value: "30788,57" } });
  fireEvent.click(screen.getByTestId("rate-check"));
  await waitFor(() => expect(screen.getByTestId("sw-import")).toBeEnabled());
  const typed = [{ currency: "VND", from: "2026-04-10", to: "2026-04-12", rate: "30788.57" }];
  const previews = calls.filter((c) => c.path === "/splitwise/preview/");
  expect(JSON.parse(previews[0].body).manual_rates).toBeUndefined();
  expect(JSON.parse(previews[1].body).manual_rates).toEqual(typed);
  fireEvent.click(screen.getByTestId("sw-import"));
  await screen.findByTestId("sw-result");
  const imported = calls.find((c) => c.path === "/splitwise/import/");
  expect(JSON.parse(imported!.body).manual_rates).toEqual(typed);
});

test("Rates Home will lack are shown as a note and do not block the import", async () => {
  mockApi(base({ status: 200, body: { ...preview(true), rates_missing: [], home_rates_missing: [RATES_MISSING] } }));
  renderPage();
  await toPreview();
  expect(screen.getByTestId("home-rates-note")).toHaveTextContent("VND · 2 days");
  expect(screen.getByTestId("sw-import")).toBeEnabled();
});

// 050: a remembered account is pre-selected AND marked, so it never looks like a plain default;
// the preview sends it as {"profile": id}.
test("a remembered account is pre-selected, marked remembered, and sent as {profile: id}", async () => {
  knownPeople = {
    accounts: [{ profile_id: 40, display_name: "Bea", via_group: "Home" }],
    remembered: [{ splitwise_user_id: 9002, member_id: null, profile_id: 40, new: false }],
  };
  const calls = mockApi(base({ status: 200, body: preview(true) }));
  renderPage();
  await toPreview();
  const select = screen.getByLabelText("Match Bea Bianchi") as HTMLSelectElement;
  expect(select.selectedOptions[0].textContent).toBe("Bea (account · Home)");
  expect(screen.getByTestId("sw-remembered-9002")).toHaveTextContent("remembered from an earlier import");
  expect(screen.queryByTestId("sw-remembered-9001")).toBeNull();
  const sent = JSON.parse(calls.filter((c) => c.path === "/splitwise/preview/")[0].body);
  expect(sent.people).toEqual({ "9001": "me", "9002": { profile: 40 } });
  fireEvent.change(select, { target: { value: "new" } });
  expect(screen.queryByTestId("sw-remembered-9002")).toBeNull();
});
