import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Outlet, Route, Routes } from "react-router-dom";

import type { ExpenseRow, GroupDetail } from "./api";
import { buildCreateBody, buildPatchBody, type FormValues } from "./lib/expenseBody";
import { decisionButtons, resultLine, rowChoice } from "./lib/bankImport";
import { resultLine as searchLine } from "./lib/expenseFilters";
import { sharesWord } from "./lib/insights";
import { ROUTER_FUTURE } from "./lib/router";
import { ruleBody, rulePatchBody, type RuleValues } from "./lib/ruleBody";
import Balances from "./pages/Balances";
import Expenses, { SOLO_JOINED } from "./pages/Expenses";
import { groupTabs, useGroup } from "./pages/GroupShell";
import Groups from "./pages/Groups";
import Insights from "./pages/Insights";
import Settings, { SOLO_ADD_NOTE } from "./pages/Settings";

const SPLIT_KEYS = ["payer_member", "preset", "params", "payers", "splits", "split_type"];

const solo = {
  id: 1,
  name: "Me",
  currency: "EUR",
  is_main: true,
  is_solo: true,
  link_active: null,
  share_token: "tok",
  my_member_id: 1,
  members: [{ id: 1, display_name: "Ann", profile_id: 1, is_guest: false, status: "joined" }],
} as unknown as GroupDetail;

const shared = {
  ...solo,
  is_solo: false,
  members: [...solo.members, { id: 2, display_name: "Bea", profile_id: null, is_guest: true, status: "unclaimed" }],
} as unknown as GroupDetail;

const tree = [
  { id: 10, name: "Food and drink", children: [{ id: 12, name: "Groceries" }] },
  { id: 20, name: "Uncategorized", children: [{ id: 21, name: "General" }] },
];

const values = (over: Partial<FormValues> = {}): FormValues => ({
  amountText: "12,50",
  currency: "EUR",
  manualRate: "",
  description: "Book",
  category: 12,
  date: "2026-11-02",
  payerId: 1,
  who: "personal",
  percent: 100,
  mode: "none",
  exactTexts: {},
  sharesTexts: {},
  subset: [1],
  ...over,
});

const row = (over: Partial<ExpenseRow> = {}): ExpenseRow =>
  ({
    id: 5,
    description: "Book",
    amount_cents: 1250,
    currency: "EUR",
    original_amount_cents: null,
    original_currency: null,
    rate_used: "1.00000000",
    date: "2026-11-02",
    category: 12,
    split_type: "personal",
    source: "manual",
    notes: "",
    payers: [{ member: 1, paid_cents: 1250 }],
    splits: [{ member: 1, owed_cents: 1250 }],
    created_at: "",
    ...over,
  }) as ExpenseRow;

interface Call {
  method: string;
  path: string;
  body: Record<string, unknown> | null;
}

/** Routes `/api/...` to canned JSON (first matching prefix wins); records every call. */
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
      const status = res.status ?? 200;
      return new Response(status === 204 ? null : JSON.stringify(res.json ?? {}), { status });
    }),
  );
  return calls;
}

/** Like GroupShell: the outlet gets the group from its query, so a refetch reaches the page. */
function Shell() {
  const q = useGroup("1");
  return q.data ? <Outlet context={q.data} /> : null;
}

function renderGroup(page: string) {
  document.cookie = "csrftoken=tok";
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter future={ROUTER_FUTURE} initialEntries={["/g/1/" + page]}>
        <Routes>
          <Route path="/g/1" element={<Shell />}>
            <Route path="expenses" element={<Expenses />} />
            <Route path="settings" element={<Settings />} />
            <Route path="insights" element={<Insights />} />
            <Route path="balances" element={<Balances />} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function soloRoutes(rows: ExpenseRow[], group: () => GroupDetail = () => solo, extra: Parameters<typeof mockApi>[0] = []) {
  return [
    ...extra,
    ["GET /me", () => ({ json: { authenticated: true, profile: { main_group_id: 1 }, guest_memberships: [] } })],
    ["GET /categories/", () => ({ json: tree })],
    ["GET /groups/1/category-defaults/", () => ({ json: { "12": { preset: "equal", params: {} } } })],
    ["GET /groups/1/expenses/", () => ({ json: { count: rows.length, page: 1, month_totals: {}, summary: { count: rows.length, total_cents: 0, our_share_cents: 0 }, results: rows } })],
    ["GET /groups/1/analytics/?by=member", () => ({ json: { currency: "EUR", from: "2026-11-01", to: "2026-11-30", rows: [], total_cents: 4321 } })],
    ["GET /groups/1/balances/", () => ({ json: { currency: "EUR", nets: {}, transfers: [], members: [] } })],
    ["GET /groups/1/bank-rows/", () => ({ json: { rows: [], category_splits: {} } })],
    ["GET /groups/1/", () => ({ json: group() })],
  ] as Parameters<typeof mockApi>[0];
}

afterEach(() => {
  vi.unstubAllGlobals();
});

// ---- request bodies ----

test("solo_create_body_writes_no_split_keys", () => {
  const body = buildCreateBody(values(), solo, null);
  expect(Object.keys(body).filter((k) => SPLIT_KEYS.includes(k))).toEqual([]);
  expect(body).toEqual({ description: "Book", date: "2026-11-02", category: 12, amount_cents: 1250 });
  const foreign = buildCreateBody(values({ currency: "USD" }), solo, "0.9");
  expect(foreign).toMatchObject({ original_currency: "USD", original_amount_cents: 1250, rate_used: "0.9" });
  expect(Object.keys(foreign).filter((k) => SPLIT_KEYS.includes(k))).toEqual([]);
  // The shared form is unchanged.
  expect(buildCreateBody(values({ who: "half" }), shared, null)).toMatchObject({ payer_member: 1, preset: "half" });
});

test("solo_patch_body_writes_no_split_keys_even_when_the_amount_changes", () => {
  const body = buildPatchBody(values({ amountText: "20" }), values(), solo);
  expect(body).toEqual({ description: "Book", date: "2026-11-02", category: 12, amount_cents: 2000 });
});

test("solo_rule_body_has_no_payer_or_split", () => {
  const v: RuleValues = { amountText: "30", description: "Gym", category: 12, payerId: 1, who: "personal", percent: 100, frequency: "monthly", day: 5, month: 1, startDate: "2026-11-01", endDate: "" };
  const body = ruleBody(v, [1], true);
  expect(["payer", "split_type", "split_params"].filter((k) => k in body)).toEqual([]);
  expect(rulePatchBody({ ...v, amountText: "35" }, v, [1], true)).toEqual({ amount_cents: 3500 });
  expect(ruleBody(v, [1, 2])).toMatchObject({ payer: 1, split_type: "personal" });
});

// ---- nav, bank review, wording ----

test("solo_group_tabs_have_no_balances", () => {
  // 051: Insights no longer depend on the viewer, so groupTabs takes only `solo`.
  expect(groupTabs(true).map(([p]) => p)).toEqual(["expenses", "insights", "recurring", "settings"]);
  expect(groupTabs(false).map(([p]) => p)).toContain("balances");
});

test("solo_bank_review_offers_add_and_skip_only", () => {
  expect(decisionButtons(true)).toEqual([
    { decision: "personal", label: "Add" },
    { decision: "skip", label: "Skip" },
  ]);
  expect(decisionButtons(false).map((b) => b.label)).toEqual(["Shared", "Personal", "Skip"]);
  // Any category works without a Shared split from the server.
  expect(rowChoice({ category: 12, preset: "equal", params: {} }, {}, 21, true)).toEqual({ category: 21, preset: "personal", params: {} });
  expect(rowChoice({ category: 12, preset: "equal", params: {} }, {}, 21)).toBeNull();
  expect(resultLine("personal", "Groceries", "", "Esselunga", true)).toBe("Added · Esselunga · Groceries");
});

test("solo_wording_says_my_spending", () => {
  expect(sharesWord(true)).toBe("my spending");
  expect(sharesWord(false)).toBe("our shares");
  expect(searchLine({ count: 2, total_cents: 3000, our_share_cents: 3000 }, true)).toBe("2 expenses · 30.00 · my spending 30.00");
});

// ---- pages ----

test("solo_expense_rows_show_only_the_amount_and_hero_spent_this_month", async () => {
  mockApi(soloRoutes([row()]));
  renderGroup("expenses");
  const item = await screen.findByTestId("expense-row");
  expect(item).toHaveTextContent("12.50");
  expect(item.textContent).not.toMatch(/you lent|you owe|personal|you paid/);
  expect(await screen.findByTestId("hero-label")).toHaveTextContent("Spent this month");
  expect(screen.getByTestId("hero-total")).toHaveTextContent("43.21 EUR");
});

test("solo_sheet_has_four_fields_and_posts_no_split", async () => {
  const calls = mockApi(soloRoutes([], () => solo, [["POST /groups/1/expenses/", () => ({ status: 201, json: row({ id: 9 }) })]]));
  renderGroup("expenses");
  const plus = await screen.findByLabelText("Add expense");
  await waitFor(() => expect(plus).toBeEnabled());
  fireEvent.click(plus);
  const sheet = await screen.findByRole("dialog", { name: "New expense" });
  expect(within(sheet).queryByText("Who paid")).toBeNull();
  expect(within(sheet).queryByText("Who it's for")).toBeNull();
  expect(within(sheet).queryByRole("group", { name: "Split mode" })).toBeNull();
  expect(within(sheet).getByText("Currency")).toBeInTheDocument();
  fireEvent.change(within(sheet).getByLabelText(/Amount/), { target: { value: "12,50" } });
  fireEvent.change(within(sheet).getByLabelText("Description"), { target: { value: "Book" } });
  fireEvent.click(within(sheet).getByRole("button", { name: "Save" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
  const post = calls.find((c) => c.method === "POST")!;
  expect(Object.keys(post.body ?? {}).filter((k) => SPLIT_KEYS.includes(k))).toEqual([]);
  expect(post.body).toMatchObject({ amount_cents: 1250, description: "Book" });
});

test("solo_sheet_switches_to_shared_form_after_a_400_and_keeps_the_fields", async () => {
  let current = solo;
  const calls = mockApi(
    soloRoutes([], () => current, [
      [
        "POST /groups/1/expenses/",
        () => {
          current = shared; // a partner joined on another device
          return { status: 400, json: { code: "invalid_request", detail: "payer_member is required" } };
        },
      ],
    ]),
  );
  renderGroup("expenses");
  const plus = await screen.findByLabelText("Add expense");
  await waitFor(() => expect(plus).toBeEnabled());
  fireEvent.click(plus);
  const sheet = await screen.findByRole("dialog", { name: "New expense" });
  fireEvent.change(within(sheet).getByLabelText(/Amount/), { target: { value: "12,50" } });
  fireEvent.change(within(sheet).getByLabelText("Description"), { target: { value: "Book" } });
  fireEvent.click(within(sheet).getByRole("button", { name: "Save" }));
  expect(await screen.findByText(SOLO_JOINED)).toBeInTheDocument();
  const again = screen.getByRole("dialog", { name: "New expense" });
  expect(within(again).getByText("Who paid")).toBeInTheDocument();
  expect(within(again).getByText("Who it's for")).toBeInTheDocument();
  expect((within(again).getByLabelText(/Amount/) as HTMLInputElement).value).toBe("12,50");
  expect((within(again).getByLabelText("Description") as HTMLInputElement).value).toBe("Book");
  // Nothing was sent a second time.
  expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
});

test("solo_settings_add_person_shows_the_note", async () => {
  mockApi(soloRoutes([], () => solo, [["GET /groups/1/recurring/status/", () => ({ json: { last_run: null } })]]));
  renderGroup("settings");
  expect(await screen.findByText(SOLO_ADD_NOTE)).toBeInTheDocument();
});

test("solo_insights_subtitle_says_my_spending_when_home_is_solo", async () => {
  window.localStorage.setItem("sharelo.insights.scope", "home"); // 051: the Home scope's subtitle
  mockApi(soloRoutes([], () => solo, [["GET /groups/1/budgets/status/", () => ({ json: { month: "2026-11", currency: "EUR", rows: [] } })], ["GET /home/analytics/", () => ({ json: { currency: "EUR", from: "2026-11-01", to: "2026-11-30", rows: [], total_cents: 0, projection_cents: null, per_month_cents: null } })]]));
  renderGroup("insights");
  expect(await screen.findByText(/Home \+ linked trips · my spending/)).toBeInTheDocument();
});

test("groups_list_tags_solo_groups_just_you", async () => {
  mockApi([
    ["GET /me", () => ({ json: { authenticated: true, profile: { main_group_id: 1 }, guest_memberships: [] } })],
    [
      "GET /groups/",
      () => ({
        json: [
          { id: 1, name: "Me", currency: "EUR", is_main: true, link_active: null, is_solo: true },
          { id: 2, name: "Home", currency: "EUR", is_main: false, link_active: true, is_solo: false },
        ],
      }),
    ],
  ]);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter future={ROUTER_FUTURE}>
        <Groups />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const me = await screen.findByRole("link", { name: /Me/ });
  expect(me).toHaveTextContent("just you");
  // 056: "Me" now carries the "Main · Home" tag, so the Home group is the link whose name starts with it
  expect(screen.getByRole("link", { name: /^Home/ })).not.toHaveTextContent("just you");
});

test("solo_balances_link_redirects_to_expenses", async () => {
  const calls = mockApi(soloRoutes([row()]));
  renderGroup("balances");
  expect(await screen.findByTestId("hero-label")).toHaveTextContent("Spent this month");
  expect(calls.some((c) => c.path.includes("/balances/") || c.path.includes("/settlements/"))).toBe(false);
});

test("test_solo_refusal_reopens_the_sheet_with_the_draft_when_the_group_reread_fails", async () => {
  let groupReads = 0;
  mockApi(
    soloRoutes([], () => solo, [
      ["POST /groups/1/expenses/", () => ({ status: 400, json: { code: "invalid_request", detail: "payer_member is required" } })],
      [
        "GET /groups/1/",
        (call) => {
          if (call.path !== "/groups/1/") {
            const hit = soloRoutes([]).find(([k]) => k !== "GET /groups/1/" && `GET ${call.path}`.startsWith(k));
            return hit ? hit[1](call) : { status: 404, json: { code: "not_found" } };
          }
          groupReads += 1;
          // The shell's first read works; the re-read after the refusal fails (038).
          return groupReads === 1 ? { json: solo } : { status: 500, json: { code: "server_error", detail: "boom" } };
        },
      ],
    ]),
  );
  renderGroup("expenses");
  const plus = await screen.findByLabelText("Add expense");
  await waitFor(() => expect(plus).toBeEnabled());
  fireEvent.click(plus);
  const sheet = await screen.findByRole("dialog", { name: "New expense" });
  fireEvent.change(within(sheet).getByLabelText(/Amount/), { target: { value: "12,50" } });
  fireEvent.change(within(sheet).getByLabelText("Description"), { target: { value: "Book" } });
  fireEvent.click(within(sheet).getByRole("button", { name: "Save" }));
  expect(await screen.findByText("payer_member is required")).toBeInTheDocument();
  const again = screen.getByRole("dialog", { name: "New expense" });
  expect((within(again).getByLabelText("Description") as HTMLInputElement).value).toBe("Book");
});
