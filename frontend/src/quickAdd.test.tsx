import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { Outlet, Route, Routes } from "react-router-dom";

import type { Described, ExpenseRow, GroupDetail } from "./api";
import AddExpensePanel from "./desktop/AddExpensePanel";
import DesktopShell from "./desktop/DesktopShell";
import DesktopExpenses from "./desktop/screens/DesktopExpenses";
import { resetWidth, setWidth } from "./desktop/testing";
import { makeGroup, mockApi, renderWith, row, tree, type Call, type Routes as ApiRoutes } from "./desktop/testkit";
import { localToday } from "./lib/dates";
import { MemoryStore, setStoreForTests } from "./lib/deviceStore";
import Expenses from "./pages/Expenses";

// Ticket 069: the add form. The line parser and the layers have their own tests in lib/.

const TWO = makeGroup();
const SEVENTY = { preset: "percentage", params: { basis_points: { "1": 7000, "2": 3000 } } };
const said = (over: Partial<Described> = {}): Described => ({ description: "Mercato", category: 12, split: SEVENTY, payer: 1, last_date: "2026-10-01", ...over }) as Described;

function api(extra: ApiRoutes = {}, group: GroupDetail = TWO, rows: ExpenseRow[] = []): ApiRoutes {
  return {
    "GET /me": () => ({ json: { authenticated: true, guest_memberships: [], profile: { id: 1, main_group_id: 1 } } }),
    "GET /groups/": () => ({ json: [{ id: 1, name: "Home", currency: "EUR", is_main: true, link_active: null, is_solo: false }] }),
    "GET /groups/1/": () => ({ json: group }),
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/category-defaults/": () => ({ json: {} }),
    "GET /groups/1/descriptions/": () => ({ json: [] }),
    "GET /groups/1/bank-rows/": () => ({ json: { rows: [], counts: {}, category_splits: {} } }),
    "GET /groups/1/balances/": () => ({ json: { currency: "EUR", members: [], transfers: [] } }),
    "GET /groups/1/expenses/": () => ({ json: { count: rows.length, page: 1, month_totals: {}, results: rows } }),
    "POST /groups/1/expenses/": () => ({ status: 201, json: row({ id: 77, description: "Mercato" }) }),
    "DELETE /groups/1/expenses/77/": () => ({ status: 204 }),
    ...extra,
  };
}

function phone(routes: ApiRoutes, group: GroupDetail = TWO, url = "/g/1/expenses"): Call[] {
  const calls = mockApi(routes);
  renderWith(
    <Routes>
      <Route path="/g/1" element={<Outlet context={group} />}>
        <Route path="expenses" element={<Expenses />} />
      </Route>
    </Routes>,
    url,
  );
  return calls;
}

async function openAdd() {
  const plus = await screen.findByLabelText("Add expense");
  await waitFor(() => expect(plus).toBeEnabled());
  fireEvent.click(plus);
  return within(await screen.findByRole("dialog", { name: "New expense" }));
}

type Q = Pick<typeof screen, "getByLabelText" | "getByRole">;
const type = (q: Q, text: string) => fireEvent.change(q.getByLabelText("In one line"), { target: { value: text } });
const press = (q: Q, name: string | RegExp) => fireEvent.click(q.getByRole("button", { name }));
const posts = (calls: Call[]) => calls.filter((c) => c.method === "POST" && c.path === "/groups/1/expenses/");
const settle = () => act(async () => void (await new Promise((r) => setTimeout(r, 0))));

/** Holds every request that matches until `release()`. */
function gate(match: (method: string, url: string) => boolean) {
  let release!: () => void;
  const open = new Promise<void>((r) => (release = r));
  const real = globalThis.fetch;
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (match(init?.method ?? "GET", url)) await open;
    return real(url, init);
  });
  return () => act(async () => release());
}

afterEach(() => {
  resetWidth();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  localStorage.clear();
});

// ---- the line and the suggestions ----

test("test_cursor_is_in_the_line_when_the_form_opens", async () => {
  phone(api());
  const form = await openAdd();
  expect(document.activeElement).toBe(form.getByLabelText("In one line"));
});

test("test_the_line_fills_the_fields_and_says_how_it_was_read", async () => {
  const calls = phone(api({ "GET /groups/1/rate/": () => ({ json: { currency: "GBP", date: "x", rate: "1.10" } }) }));
  const form = await openAdd();
  type(form, "20 gbp taxi yesterday");
  expect(form.getByLabelText(/^Amount/)).toHaveValue("20.00");
  expect(form.getByLabelText("Description")).toHaveValue("taxi");
  expect(form.getByLabelText("Currency")).toHaveValue("GBP");
  expect(form.getByTestId("read-as")).toHaveTextContent(/^20\.00 GBP · taxi · yesterday, \d+ [A-Z][a-z]{2}$/);
  await waitFor(() => expect(form.getByRole("button", { name: "Save" })).toBeEnabled());
  press(form, "Save");
  await waitFor(() => expect(posts(calls)).toHaveLength(1));
  expect(posts(calls)[0].body).toMatchObject({ original_currency: "GBP", original_amount_cents: 2000, description: "taxi" });
  expect(posts(calls)[0].body!.date).not.toBe(localToday());
});

test("test_two_possible_amounts_keep_save_off_until_one_is_tapped", async () => {
  const calls = phone(api());
  const form = await openAdd();
  type(form, "7 days pass 20");
  expect(form.getByText("Which is the amount?")).toBeInTheDocument();
  expect(form.getByLabelText(/^Amount/)).toHaveValue("");
  expect(form.getByRole("button", { name: "Save" })).toBeDisabled();
  press(form, "20.00");
  expect(form.getByRole("button", { name: "Save" })).toBeEnabled();
  press(form, "Save");
  await waitFor(() => expect(posts(calls)).toHaveLength(1));
  expect(posts(calls)[0].body).toMatchObject({ amount_cents: 2000, description: "7 days pass" });
});

// KEY 2
test("test_a_category_set_by_hand_stays_when_a_suggestion_arrives_later", async () => {
  const calls = phone(api({ "GET /groups/1/descriptions/?text=": () => ({ json: [said()] }) }));
  const release = gate((_, url) => url.includes("descriptions/?text="));
  const form = await openAdd();
  type(form, "12.50 mercato 7th");
  // Long enough for the question to be on its way (400 ms after the last letter).
  await act(async () => void (await new Promise((r) => setTimeout(r, 500))));
  press(form, /Uncategorized › General/);
  fireEvent.click(form.getByRole("tab", { name: "Food and drink" }));
  fireEvent.click(form.getByRole("option", { name: "Dining out" }));
  await release();
  await waitFor(() => expect(calls.some((c) => c.path.includes("?text="))).toBe(true));
  await settle();
  expect(form.getByRole("button", { name: /Food and drink › Dining out/ })).toBeInTheDocument();
  expect(form.queryByTestId("from-last-time")).toBeNull();
  press(form, "Save");
  await waitFor(() => expect(posts(calls)).toHaveLength(1));
  expect(posts(calls)[0].body).toMatchObject({ category: 11, preset: "half", description: "mercato 7th" });
});

test("test_the_same_late_suggestion_fills_an_untouched_form", async () => {
  const calls = phone(api({ "GET /groups/1/descriptions/?text=": () => ({ json: [said()] }) }));
  const release = gate((_, url) => url.includes("descriptions/?text="));
  const form = await openAdd();
  type(form, "12.50 mercato 7th");
  await act(async () => void (await new Promise((r) => setTimeout(r, 500))));
  expect(form.getByRole("button", { name: /Uncategorized › General/ })).toBeInTheDocument();
  await release();
  expect(await form.findByTestId("from-last-time")).toHaveTextContent("Category and split from last time.");
  press(form, "Save");
  await waitFor(() => expect(posts(calls)).toHaveLength(1));
  expect(posts(calls)[0].body).toMatchObject({ category: 12, preset: "percentage", params: { percent_payer: 70 } });
});

test("test_save_sends_what_is_shown_while_the_question_is_open", async () => {
  const calls = phone(api({ "GET /groups/1/descriptions/?text=": () => ({ json: [said()] }) }));
  const release = gate((_, url) => url.includes("descriptions/?text="));
  const form = await openAdd();
  type(form, "12.50 mercato 7th");
  await act(async () => void (await new Promise((r) => setTimeout(r, 500))));
  press(form, "Save");
  await waitFor(() => expect(posts(calls)).toHaveLength(1));
  expect(posts(calls)[0].body).toMatchObject({ category: 21, preset: "half" });
  await release();
});

test("test_a_listed_description_needs_no_network", async () => {
  const calls = phone(api({ "GET /groups/1/descriptions/": () => ({ json: [said()] }) }));
  const form = await openAdd();
  await form.findByRole("button", { name: "Mercato" });
  type(form, "12.50 MERCATO");
  expect(form.getByTestId("from-last-time")).toBeInTheDocument();
  expect(form.getByTestId("who-how")).toHaveTextContent("You paid · Me 70%, Bea 30%");
  await act(async () => void (await new Promise((r) => setTimeout(r, 500))));
  expect(calls.some((c) => c.path.includes("?text="))).toBe(false);
});

test("test_a_split_that_cannot_be_repeated_is_said", async () => {
  phone(api({ "GET /groups/1/descriptions/": () => ({ json: [said({ split: null })] }) }));
  const form = await openAdd();
  fireEvent.click(await form.findByRole("button", { name: "Mercato" }));
  expect(form.getByTestId("from-last-time")).toHaveTextContent("Category from last time. Last time's split can't be repeated, using the category's.");
});

test("test_chips_are_the_newest_and_narrow_while_typing", async () => {
  const names = ["2026", "SRL", "Mercato", "Super mercato", "Bar", "Taxi", "Rent"];
  phone(api({ "GET /groups/1/descriptions/": () => ({ json: names.map((description) => said({ description })) }) }));
  const form = await openAdd();
  const chips = async () => within(await form.findByRole("group", { name: "Used before" })).getAllByRole("button").map((b) => b.textContent);
  expect(await chips()).toEqual(names.slice(0, 6)); // texts whose key strips to nothing are chips too
  type(form, "12.50 merc");
  expect(await chips()).toEqual(["Mercato", "Super mercato"]);
  press(form, "Mercato");
  expect(form.getByLabelText("Description")).toHaveValue("Mercato");
  expect(form.getByLabelText(/^Amount/)).toHaveValue("12.50");
});

test("test_an_empty_or_blank_form_asks_the_server_nothing", async () => {
  const calls = phone(api());
  const form = await openAdd();
  type(form, "   ");
  await act(async () => void (await new Promise((r) => setTimeout(r, 500))));
  expect(calls.filter((c) => c.path.includes("?text="))).toEqual([]);
  expect(form.queryByRole("group", { name: "Used before" })).toBeNull();
});

test("test_a_search_does_not_change_the_forms_suggestions", async () => {
  const found = [row({ id: 3, description: "Found by search", category: 11 })];
  phone(api({ "GET /groups/1/descriptions/": () => ({ json: [said()] }) }, TWO, found), TWO, "/g/1/expenses?q=found");
  await screen.findByText("Found by search");
  const form = await openAdd();
  expect(await form.findByRole("button", { name: "Mercato" })).toBeInTheDocument();
  expect(form.queryByRole("button", { name: "Found by search" })).toBeNull();
  expect(form.getByRole("button", { name: /Food and drink › Groceries/ })).toBeInTheDocument();
});

// ---- who and how ----

const FIXTURE = path.resolve(__dirname, "../../backend/tests/fixtures/069_who_how_bodies.json");

test("test_the_five_buttons_send_the_bodies_the_backend_tests_post", async () => {
  const labels = { equal: "Split equally", only_me: "Only me", only_other: "Only Bea", all_for_other: "I paid all for Bea", other_paid_equal: "Bea paid, split" };
  const calls = phone(api());
  const form = await openAdd();
  const bodies: Record<string, unknown> = {};
  for (const [key, label] of Object.entries(labels)) {
    type(form, "12.50 mercato");
    press(form, label);
    expect(form.getByRole("button", { name: label })).toHaveAttribute("aria-pressed", "true");
    const before = posts(calls).length;
    press(form, "Save and add another");
    await waitFor(() => expect(posts(calls)).toHaveLength(before + 1));
    await waitFor(() => expect(form.getByLabelText("In one line")).toHaveValue(""));
    const { payer_member, preset, params } = posts(calls)[before].body as Record<string, unknown>;
    const who = (id: unknown) => (id === 1 ? "$me" : "$other");
    bodies[key] = { payer_member: who(payer_member), preset, ...(params ? { params: { other_id: who((params as { other_id: number }).other_id) } } : {}) };
  }
  const old = JSON.parse(readFileSync(FIXTURE, "utf8"));
  if (process.env.UPDATE_FIXTURES === "1") {
    expect(process.env.CI, "UPDATE_FIXTURES is refused under CI").toBeFalsy();
    writeFileSync(FIXTURE, `${JSON.stringify({ ...old, bodies }, null, 2)}\n`);
  }
  expect(bodies).toEqual(old.bodies);
});

// ---- add again ----

const copied = async (r: ExpenseRow, group = TWO, extra: ApiRoutes = {}) => {
  const calls = phone(api(extra, group, [r]), group);
  fireEvent.click(await screen.findByText(r.description));
  press(within(await screen.findByRole("dialog", { name: "Edit expense" })), "Add again");
  return { calls, form: within(await screen.findByRole("dialog", { name: "New expense" })) };
};

test.each([
  ["equal", row(), { preset: "half" }],
  ["percentage", row({ amount_cents: 1000, payers: [{ member: 2, paid_cents: 1000 }], splits: [{ member: 1, owed_cents: 300 }, { member: 2, owed_cents: 700 }] }), { preset: "percentage", params: { percent_payer: 70 }, payer_member: 2 }],
  ["exact", row({ split_type: "exact", amount_cents: 1000, splits: [{ member: 1, owed_cents: 333 }, { member: 2, owed_cents: 667 }] }), { preset: "exact", params: { cents: { "1": 333, "2": 667 } } }],
])("test_add_again_copies_a_%s_expense_with_todays_date", async (_name, r, split) => {
  // The suggestion for the same text says something else; the copied expense wins.
  const { calls, form } = await copied(r, TWO, { "GET /groups/1/descriptions/": () => ({ json: [said({ description: "Rent", category: 11, split: { preset: "personal", params: {} } })] }) });
  await settle();
  expect(posts(calls)).toEqual([]);
  press(form, "Save");
  await waitFor(() => expect(posts(calls)).toHaveLength(1));
  expect(posts(calls)[0].body).toMatchObject({ description: "Rent", amount_cents: r.amount_cents, category: 12, date: localToday(), payer_member: 1, ...split });
});

test("test_add_again_of_a_foreign_expense_uses_todays_rate", async () => {
  const usd = { amount_cents: 1100, original_amount_cents: 2200, original_currency: "USD", rate_used: "0.50000000" };
  const { calls, form } = await copied(row({ ...usd, split_type: "exact", splits: [{ member: 1, owed_cents: 333 }, { member: 2, owed_cents: 767 }] }), TWO, {
    "GET /groups/1/rate/": () => ({ json: { currency: "USD", date: "x", rate: "0.90" } }),
  });
  expect(await form.findByTestId("converted")).toHaveTextContent("≈ 19.80 EUR");
  expect(form.getByTestId("from-last-time")).toHaveTextContent("Last time's split can't be repeated");
  press(form, "Save");
  await waitFor(() => expect(posts(calls)).toHaveLength(1));
  expect(posts(calls)[0].body).toMatchObject({ original_amount_cents: 2200, original_currency: "USD", preset: "half" });
  expect(posts(calls)[0].body).not.toHaveProperty("rate_used");
});

test("test_add_again_drops_a_category_no_longer_offered", async () => {
  const { form } = await copied(row({ category: 999 }));
  expect(form.getByRole("button", { name: /Uncategorized › General/ })).toBeInTheDocument();
});

test("test_add_again_is_not_offered_for_several_payers", async () => {
  phone(api({}, TWO, [row({ payers: [{ member: 1, paid_cents: 2000 }, { member: 2, paid_cents: 2210 }] })]));
  fireEvent.click(await screen.findByText("Rent"));
  const sheet = within(await screen.findByRole("dialog", { name: "Edit expense" }));
  expect(sheet.getByRole("button", { name: "Delete" })).toBeInTheDocument();
  expect(sheet.queryByRole("button", { name: "Add again" })).toBeNull();
});

test("test_desktop_add_again_opens_the_shells_panel_filled_in", async () => {
  setWidth(1440);
  const calls = mockApi(api({}, TWO, [row({ description: "Rent" })]));
  renderWith(
    <Routes>
      <Route element={<DesktopShell />}>
        <Route path="/g/1" element={<Outlet context={TWO} />}>
          <Route path="expenses" element={<DesktopExpenses />} />
        </Route>
      </Route>
    </Routes>,
    "/g/1/expenses",
  );
  fireEvent.click(await screen.findByRole("row", { name: /^Rent,/ }));
  press(within(await screen.findByRole("dialog", { name: "Edit expense" })), "Add again");
  await screen.findByLabelText("In one line"); // the panel first shows that it is loading
  const panel = within(screen.getByRole("dialog", { name: "Add expense" }));
  expect(await panel.findByLabelText("Description")).toHaveValue("Rent");
  expect(screen.queryByRole("dialog", { name: "Edit expense" })).toBeNull();
  expect(panel.getByLabelText("Date")).toHaveValue(localToday());
  press(panel, "Save");
  await waitFor(() => expect(posts(calls)).toHaveLength(1));
  expect(posts(calls)[0].body).toMatchObject({ description: "Rent", amount_cents: 4210, preset: "half" });
});

// ---- save and add another ----

test("test_add_another_keeps_date_and_payer_and_clears_the_rest", async () => {
  const calls = phone(api());
  const form = await openAdd();
  type(form, "12.50 mercato");
  press(form, "Bea paid, split");
  fireEvent.change(form.getByLabelText("Date"), { target: { value: "2026-11-03" } });
  press(form, "Save and add another");
  await waitFor(() => expect(form.getByLabelText("In one line")).toHaveValue(""));
  expect(document.activeElement).toBe(form.getByLabelText("In one line"));
  expect(form.getByLabelText(/^Amount/)).toHaveValue("");
  expect(form.getByLabelText("Description")).toHaveValue("");
  expect(form.getByLabelText("Date")).toHaveValue("2026-11-03");
  expect(form.getByRole("button", { name: "Undo" })).toBeInTheDocument();
  type(form, "3 tea");
  press(form, "Save");
  await waitFor(() => expect(posts(calls)).toHaveLength(2));
  expect(posts(calls)[1].body).toMatchObject({ description: "tea", amount_cents: 300, date: "2026-11-03", payer_member: 2, preset: "half" });
});

test("test_a_refused_add_another_keeps_everything_and_can_be_sent_again", async () => {
  let refuse = true;
  const calls = phone(api({ "POST /groups/1/expenses/": () => (refuse ? { status: 400, json: { code: "x", detail: "Not today" } } : { status: 201, json: row({ id: 77 }) }) }));
  const form = await openAdd();
  type(form, "12.50 mercato");
  press(form, "Only me");
  press(form, "Save and add another");
  expect(await form.findByText("Not today")).toBeInTheDocument();
  expect(form.getByLabelText("In one line")).toHaveValue("12.50 mercato");
  expect(form.getByRole("button", { name: "Only me" })).toHaveAttribute("aria-pressed", "true");
  refuse = false;
  press(form, "Save and add another");
  await waitFor(() => expect(posts(calls)).toHaveLength(2));
  expect(posts(calls)[1].body).toEqual(posts(calls)[0].body);
  await waitFor(() => expect(form.queryByText("Not today")).toBeNull());
});

test("test_what_is_typed_while_the_save_is_on_its_way_stays", async () => {
  const calls = phone(api());
  const release = gate((method) => method === "POST");
  const form = await openAdd();
  type(form, "12.50 mercato");
  press(form, "Only me");
  press(form, "Save and add another");
  type(form, "3 tea");
  await release();
  await form.findByRole("button", { name: "Undo" });
  expect(form.getByLabelText("In one line")).toHaveValue("3 tea");
  expect(form.getByRole("button", { name: "Split equally" })).toHaveAttribute("aria-pressed", "true");
  press(form, "Save");
  await waitFor(() => expect(posts(calls)).toHaveLength(2));
  expect(posts(calls)[1].body).toMatchObject({ description: "tea", amount_cents: 300, preset: "half" });
});

test("test_a_failed_save_waits_for_the_form_that_is_open", async () => {
  phone(api({ "POST /groups/1/expenses/": () => ({ status: 400, json: { code: "x", detail: "Not today" } }) }));
  const release = gate((method) => method === "POST");
  type(await openAdd(), "12.50 mercato");
  press(screen, "Save");
  const second = await openAdd();
  type(second, "3 tea");
  await release();
  await settle();
  expect(second.getByLabelText("In one line")).toHaveValue("3 tea");
  press(second, "Close");
  const back = within(await screen.findByRole("dialog", { name: "New expense" }));
  expect(back.getByText("Not today")).toBeInTheDocument();
  expect(back.getByLabelText("Description")).toHaveValue("mercato");
  expect(back.getByLabelText(/^Amount/)).toHaveValue("12.50");
});

// ---- one request per form, Undo ----

test.each(["Save", "Save and add another"])("test_two_taps_in_one_tick_on_%s_send_one_request", async (name) => {
  const calls = phone(api());
  const release = gate((method) => method === "POST");
  const form = await openAdd();
  type(form, "12.50 mercato");
  const button = form.getByRole("button", { name });
  // One act: React renders nothing between the two, so only the lock can stop the second.
  act(() => {
    button.click();
    button.click();
  });
  await release();
  await settle();
  expect(posts(calls)).toHaveLength(1);
});

test("test_taps_do_nothing_for_a_moment_after_save_closes_the_form", async () => {
  setStoreForTests(new MemoryStore());
  onTestFinished(() => setStoreForTests(null));
  phone(api());
  const form = await openAdd();
  type(form, "12.50 mercato");
  await settle();
  vi.useFakeTimers();
  press(form, "Save");
  await act(async () => void (await vi.advanceTimersByTimeAsync(0))); // 087: the form closes once it is stored
  expect(screen.queryByRole("dialog", { name: "New expense" })).toBeNull();
  expect(screen.getByTestId("tap-shield")).toBeInTheDocument();
  await act(async () => void (await vi.advanceTimersByTimeAsync(450)));
  expect(screen.queryByTestId("tap-shield")).toBeNull();
});

const SHOWN = { phone: 390, desktop: 1440 };

test.each(["phone", "desktop"] as const)("test_undo_time_starts_at_the_servers_answer_%s", async (layout) => {
  setWidth(SHOWN[layout]);
  const calls = mockApi(api());
  const release = gate((method) => method === "POST");
  const page = (
    <Route path="/g/1" element={<Outlet context={TWO} />}>
      <Route path="expenses" element={layout === "phone" ? <Expenses /> : <DesktopExpenses />} />
    </Route>
  );
  renderWith(<Routes>{layout === "phone" ? page : <Route element={<DesktopShell />}>{page}</Route>}</Routes>, "/g/1/expenses");
  const add = await screen.findByRole("button", { name: "Add expense" });
  await waitFor(() => expect(add).toBeEnabled());
  fireEvent.click(add);
  const line = await screen.findByLabelText("In one line");
  fireEvent.change(line, { target: { value: "12.50 mercato" } });
  await settle();
  vi.useFakeTimers();
  const wait = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await wait(8000);
  expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
  await release();
  await wait(0);
  await wait(9900);
  expect(screen.getByRole("button", { name: "Undo" })).toBeInTheDocument();
  await wait(200);
  expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
  expect(posts(calls)).toHaveLength(1);
});

test("test_undo_time_runs_on_when_the_form_closes", async () => {
  phone(api());
  const form = await openAdd();
  type(form, "12.50 mercato");
  await settle();
  vi.useFakeTimers();
  const wait = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
  press(form, "Save and add another");
  await wait(0);
  await wait(6000);
  expect(form.getByRole("button", { name: "Undo" })).toBeInTheDocument();
  press(form, "Close");
  await wait(3900);
  expect(screen.getByRole("button", { name: "Undo" })).toBeInTheDocument();
  await wait(200);
  expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
});

test("test_undo_of_the_expense_being_edited_closes_its_sheet", async () => {
  const calls = phone(api({ "GET /groups/1/expenses/": () => ({ json: { count: 1, page: 1, month_totals: {}, results: [row({ id: 77, description: "Mercato" })] } }) }));
  const form = await openAdd();
  type(form, "12.50 mercato");
  press(form, "Save");
  await screen.findByRole("button", { name: "Undo" });
  fireEvent.click(within(screen.getByTestId("expense-row")).getByRole("button"));
  press(within(await screen.findByRole("dialog", { name: "Edit expense" })), "Undo");
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE")).toBe(true));
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("test_desktop_refusal_keeps_the_line_as_typed", async () => {
  mockApi(api({ "POST /groups/1/expenses/": () => ({ status: 400, json: { code: "x", detail: "Not today" } }) }));
  renderWith(<AddExpensePanel groupId={1} onClose={() => {}} onSaved={() => {}} />);
  await screen.findByLabelText("In one line");
  type(screen, "12.50 mercato");
  press(screen, "Save");
  expect(await screen.findByText("Not today")).toBeInTheDocument();
  expect(screen.getByLabelText("In one line")).toHaveValue("12.50 mercato");
});
