import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import { LOST_ANSWER } from "./lib/splitwiseApi";
import { ROUTER_FUTURE } from "./lib/router";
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
      <MemoryRouter future={ROUTER_FUTURE} initialEntries={["/import/splitwise"]}>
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
  fireEvent.click(await screen.findByTestId("sw-preview"));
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
