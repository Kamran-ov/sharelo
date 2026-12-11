import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Outlet, Route, Routes } from "react-router-dom";

import type { GroupDetail } from "./api";
import { ROUTER_FUTURE } from "./lib/router";
import BankImport, { ALREADY_DECIDED } from "./pages/BankImport";

const group = {
  id: 1,
  name: "Home",
  currency: "EUR",
  is_main: true,
  is_solo: false,
  link_active: null,
  share_token: "tok",
  my_member_id: 1,
  members: [
    { id: 1, display_name: "Ann", profile_id: 1, is_guest: false, status: "joined" },
    { id: 2, display_name: "Bea", profile_id: 2, is_guest: false, status: "joined" },
  ],
} as unknown as GroupDetail;

const tree = [{ id: 10, name: "Food and drink", children: [{ id: 12, name: "Groceries" }] }];

const suggestion = { category: 12, category_name: "Groceries", decision: "shared", preset: "equal", params: {}, basis: "rule", rule: 3, description: "Esselunga", times_used: 0 };

function row(id: number, over: Record<string, unknown> = {}) {
  return { id, date: "2026-11-13", amount_cents: 4210, currency: "EUR", description: "ESSELUNGA 4417", merchant: "ESSELUNGA 4417", source: "bank", direction: "out", hints: [], status: "pending", suggestion, possibly_recorded: null, bulk_eligible: true, result: null, ...over };
}

function listBody(rows: ReturnType<typeof row>[], bulkCount: number, cents: number) {
  return {
    rows,
    counts: { to_review: rows.length, suggested: bulkCount, possibly_added: rows.filter((r) => r.possibly_recorded).length, done: 0, skipped: 0 },
    bulk: { count: bulkCount, totals: bulkCount ? [{ currency: "EUR", cents }] : [] },
    category_splits: { "12": { preset: "equal", params: {} } },
  };
}

interface Call {
  method: string;
  path: string;
  body: Record<string, unknown> | null;
}

function mockApi(routes: [string, (call: Call) => { status?: number; json?: unknown }][]) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      const call: Call = { method: init?.method ?? "GET", path, body: init?.body ? JSON.parse(init.body as string) : null };
      calls.push(call);
      const hit = routes.find(([k]) => `${call.method} ${path}`.startsWith(k));
      const res = hit ? hit[1](call) : { status: 404, json: { code: "not_found", detail: "no route" } };
      return new Response(JSON.stringify(res.json ?? {}), { status: res.status ?? 200 });
    }),
  );
  return calls;
}

function Shell() {
  return <Outlet context={group} />;
}

function renderPage() {
  document.cookie = "csrftoken=tok";
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter future={ROUTER_FUTURE} initialEntries={["/g/1/bank-import"]}>
        <Routes>
          <Route path="/g/1" element={<Shell />}>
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

test("test_resolve_409_shows_already_decided", async () => {
  let lists = 0;
  mockApi([
    ["GET /categories/", () => ({ json: tree })],
    ["GET /groups/1/bank-rows/", () => ((lists += 1), { json: listBody([row(7)], 1, 4210) })],
    ["POST /groups/1/bank-rows/7/resolve", () => ({ status: 409, json: { code: "row_already_resolved", detail: "row 7 is shared" } })],
  ]);
  renderPage();
  const card = await screen.findByTestId("bank-row");
  fireEvent.click(within(card).getByRole("button", { name: "Shared" }));
  expect(await within(card).findByRole("alert")).toHaveTextContent(ALREADY_DECIDED);
  await waitFor(() => expect(lists).toBe(2));
});

test("test_flagged_row_offers_link_and_sends_the_expense", async () => {
  const recorded = { expense: 55, description: "Esselunga", date: "2026-11-12", amount_cents: 4210, currency: "EUR" };
  const calls = mockApi([
    ["GET /categories/", () => ({ json: tree })],
    ["GET /groups/1/bank-rows/", () => ({ json: listBody([row(7, { possibly_recorded: recorded, bulk_eligible: false })], 0, 0) })],
    ["POST /groups/1/bank-rows/7/link", () => ({ json: { row: { id: 7, status: "linked" }, expense: 55, rule: null } })],
  ]);
  renderPage();
  const banner = await screen.findByTestId("possibly-recorded");
  expect(banner).toHaveTextContent("Looks like Esselunga · 12 Nov you added by hand");
  expect(screen.queryByTestId("bulk-accept")).toBeNull();
  fireEvent.click(within(banner).getByRole("button", { name: "Link" }));
  expect(await screen.findByTestId("result-line")).toHaveTextContent("Linked to Esselunga");
  expect(calls.find((c) => c.method === "POST")?.body).toEqual({ expense: 55 });
});

test("test_add_anyway_reveals_the_usual_buttons", async () => {
  const recorded = { expense: 55, description: "Esselunga", date: "2026-11-12", amount_cents: 4210, currency: "EUR" };
  mockApi([
    ["GET /categories/", () => ({ json: tree })],
    ["GET /groups/1/bank-rows/", () => ({ json: listBody([row(7, { possibly_recorded: recorded, bulk_eligible: false })], 0, 0) })],
  ]);
  renderPage();
  const card = await screen.findByTestId("bank-row");
  expect(within(card).queryByRole("button", { name: "Shared" })).toBeNull();
  fireEvent.click(within(card).getByRole("button", { name: "Add anyway" }));
  expect(within(card).getByRole("button", { name: "Shared" })).toBeInTheDocument();
});

test("test_bulk_confirm_restates_count_and_total_and_sends_those_rows", async () => {
  let posted = false;
  const other = row(9, { bulk_eligible: false, suggestion: { ...suggestion, basis: "none" } });
  const calls = mockApi([
    ["GET /categories/", () => ({ json: tree })],
    // After the write the refetched list no longer holds 7 (added) or 8 (decided elsewhere).
    ["GET /groups/1/bank-rows/", () => ({ json: posted ? listBody([other], 0, 0) : listBody([row(7), row(8, { amount_cents: 1000, merchant: "FARMACIA" }), other], 2, 5210) })],
    ["POST /groups/1/bank-rows/resolve-suggested", () => ((posted = true), { json: { created: [{ row: 7, expense: 70 }], refused: [{ row: 8, code: "not_pending", detail: "" }], totals: [{ currency: "EUR", cents: 4210 }] } })],
  ]);
  renderPage();
  fireEvent.click(await screen.findByRole("button", { name: "Accept 2 from your rules (52.10)" }));
  const confirm = screen.getByTestId("bulk-confirm");
  expect(confirm).toHaveTextContent("Add 2 expenses, 52.10 in total, each with its suggested category and split.");
  fireEvent.click(within(confirm).getByRole("button", { name: "Add 2" }));
  const result = await screen.findByTestId("bulk-result");
  expect(result).toHaveTextContent("1 added · 42.10");
  expect(within(result).getByTestId("bulk-refused")).toHaveTextContent("FARMACIA · already decided");
  expect(calls.find((c) => c.method === "POST")?.body).toEqual({ row_ids: [7, 8] });
});
